"""Test whether feedback remains bound to the correct visit after a sequential handoff."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path

from tools.continuity_fork import start_reader
from tools.game_save import encode
from tools.odor_memory import CUES, N_CHANNELS, Memory, grade
from tools.wave_archive import nor_roundtrip


SCHEMA = "exo-repeated-episodes/1"
QUESTIONS = ((CUES[0], 1), (CUES[0], 2), (CUES[1], 1), (CUES[1], 2),
             (CUES[0], 3), (CUES[1], 3), (CUES[4], 1))
LABELS = ("A1", "A2", "B1", "B2", "A3", "B3", "E1")


def pattern(values):
    if (not isinstance(values, (list, tuple)) or len(values) != 8
            or any(type(v) is not int or not 0 <= v < N_CHANNELS for v in values)
            or len(set(values)) != 8):
        raise ValueError("Expected eight distinct sensory channels")
    return tuple(sorted(values))


class Episodes:
    def __init__(self):
        self.last = {}
        self.events = []

    def experience(self, cue, reward):
        cue = pattern(cue)
        if type(reward) is not int or reward not in (0, 1):
            raise ValueError("Expected reward present or absent")
        visit = self.last.get(cue, 0) + 1
        self.last[cue] = visit
        self.events.append((cue, visit, reward))

    def reports(self):
        by_visit = {(cue, visit): reward for cue, visit, reward in self.events}
        reports = []
        for cue, visit in QUESTIONS:
            if (cue, visit) in by_visit:
                reports.append(("remembered", by_visit[cue, visit]))
            elif visit <= self.last.get(cue, 0):
                reports.append(("missing_feedback", None))
            else:
                reports.append(("no_recorded_visit", None))
        return reports

    def save(self):
        return encode(dict(schema=SCHEMA, last=sorted(self.last.items()), events=self.events))

    @classmethod
    def load(cls, blob):
        data = json.loads(blob)
        if not isinstance(data, dict) or data.keys() != {"schema", "last", "events"} or data["schema"] != SCHEMA:
            raise ValueError("Unknown episode checkpoint")
        result = cls()
        for channels, last in data["last"]:
            cue = pattern(channels)
            if cue in result.last or type(last) is not int or last < 1:
                raise ValueError("Invalid visit counter")
            result.last[cue] = last
        previous = {}
        for channels, visit, reward in data["events"]:
            cue = pattern(channels)
            if type(visit) is not int or not previous.get(cue, 0) < visit <= result.last.get(cue, 0):
                raise ValueError("Invalid visit number or event order")
            if type(reward) is not int or reward not in (0, 1):
                raise ValueError("Invalid feedback")
            previous[cue] = visit
            result.events.append((cue, visit, reward))
        return result


def positional_view(blob):
    data = json.loads(blob)
    return encode(dict(last=data["last"], events=[(cue, value) for cue, _, value in data["events"]]))


def read_positions(blob):
    events = json.loads(blob)["events"]
    seen = defaultdict(list)
    for cue, value in events:
        seen[tuple(cue)].append(value)
    return [seen[cue][visit - 1] if len(seen[cue]) >= visit else None for cue, visit in QUESTIONS]


def train_worker(channel, snapshot, writable):
    with channel:
        while True:
            command, experiences = channel.recv()
            if command == "stop":
                return
            if command != "train":
                raise ValueError("Expected an experience sequence")
            old_format, new_format = Memory(), Episodes()
            for cue, reward in experiences:
                old_format.experience(cue, reward)
                new_format.experience(cue, reward)
            channel.send((old_format.save(), new_format.save(), [value for _, value in new_format.reports()]))


def reader_worker(channel, snapshot, writable):
    with channel:
        while True:
            command, message = channel.recv()
            if command == "stop":
                return
            if command == "positional":
                channel.send(read_positions(message))
            elif command == "recall":
                channel.send(Episodes.load(message).reports())
            elif command == "append" and writable:
                raw, cue, value = message
                memory = Episodes.load(raw)
                memory.experience(cue, value)
                channel.send(memory.save())
            else:
                raise ValueError("Unsupported destination operation")


def tally(counts, expected, observed):
    if len(expected) != len(observed):
        raise AssertionError("Incomplete observations")
    counts.update(grade(w, a) for w, a in zip(expected, observed))


def legacy_bounds(groups):
    n_items = n_sequences = count = 0
    for rows in groups.values():
        count += len(rows)
        n_items += sum(max(Counter(column).values()) for column in zip(*rows))
        n_sequences += max(Counter(rows).values())
    return dict(histories=count, distinct_bytes=len(groups), max_correct_items=n_items,
                total_items=4 * count, max_whole_histories=n_sequences)


def run():
    trained = []
    groups = defaultdict(list)
    with start_reader(None, target=train_worker) as (train, _):
        for a_steps in combinations(range(4), 2):
            order = tuple(0 if i in a_steps else 1 for i in range(4))
            for feedback in product((0, 1), repeat=4):
                events = [(CUES[i], r) for i, r in zip(order, feedback)]
                legacy, archive, source = train("train", events)
                # External event log, indexed independently of the stored visit numbers.
                indices = sorted(range(4), key=lambda j: order[j])
                truth = tuple(feedback[j] for j in indices)
                trained.append((order, feedback, indices, truth, archive, source))
                groups[legacy].append(truth)

    before = {k: Counter() for k in ("source", "complete", "restored_foils", "complete_vs_source",
                                       "stable_id_vs_original", "positional_vs_original",
                                       "shifted_positional", "surviving_ids", "missing_ids")}
    status_checks = Counter()
    next_archives = []
    witness = []
    sample = None
    with start_reader(None, target=reader_worker) as (ask, _):
        for order, feedback, indices, truth, archive, source in trained:
            for drop in (None, 0, 1, 2, 3):
                data = json.loads(archive)
                missing = None
                if drop is not None:
                    del data["events"][drop]
                    missing = indices.index(drop)
                restored = nor_roundtrip(encode(data))
                reports = ask("recall", restored)
                answers = [value for _, value in reports]
                for k, (status, _) in enumerate(reports):
                    want = "no_recorded_visit" if k >= 4 else ("missing_feedback" if k == missing else "remembered")
                    status_checks["compared"] += 1
                    status_checks["correct"] += status == want
                if missing is None:
                    tally(before["source"], truth, source[:4])
                    tally(before["complete"], truth, answers[:4])
                    tally(before["restored_foils"], [None] * 3, answers[4:])
                    before["complete_vs_source"]["unchanged"] += sum(x == y for x, y in zip(source, answers))
                    before["complete_vs_source"]["compared"] += len(source)
                else:
                    positional = nor_roundtrip(positional_view(restored))
                    naive = ask("positional", positional)
                    tally(before["positional_vs_original"], truth, naive[:4])
                    tally(before["stable_id_vs_original"], truth, answers[:4])
                    tally(before["missing_ids"], [None], [answers[missing]])
                    for k in range(4):
                        if k != missing:
                            tally(before["surviving_ids"], [truth[k]], [answers[k]])
                    if missing in (0, 2):
                        # First visit is gone; its second visit now occupies position 1.
                        if naive[missing] != truth[missing + 1]:
                            raise AssertionError("Unexpected positional attribution")
                        kind = "same_feedback" if naive[missing] == truth[missing] else "different_feedback"
                        before["shifted_positional"][kind] += 1
                    if order == (0, 0, 1, 1) and ((feedback == (0, 1, 0, 1) and drop == 0) or
                                                    (feedback == (1, 0, 0, 1) and drop == 1)):
                        witness.append((positional, truth[0]))
                for new_reward in (0, 1):
                    updated = ask("append", (restored, CUES[0], new_reward))
                    next_archives.append((updated, truth, missing, new_reward))
                    if (order, feedback, missing, new_reward) == ((0, 1, 0, 1), (1, 0, 0, 1), None, 1):
                        sample = updated

    after = {k: Counter() for k in ("surviving_old", "missing_old", "third_A", "other_foils",
                                      "third_A_after_loss_of_second_A")}
    with start_reader(None, writable=False, target=reader_worker) as (ask, _):
        for archive, truth, missing, new_reward in next_archives:
            reports = ask("recall", nor_roundtrip(archive))
            answers = [value for _, value in reports]
            for k, (status, _) in enumerate(reports):
                want = "no_recorded_visit" if k >= 5 else ("missing_feedback" if k == missing else "remembered")
                status_checks["compared"] += 1
                status_checks["correct"] += status == want
            for k in range(4):
                if k == missing:
                    tally(after["missing_old"], [None], [answers[k]])
                else:
                    tally(after["surviving_old"], [truth[k]], [answers[k]])
            tally(after["third_A"], [new_reward], [answers[4]])
            tally(after["other_foils"], [None, None], answers[5:])
            if missing == 1:
                tally(after["third_A_after_loss_of_second_A"], [new_reward], [answers[4]])
    if len(witness) != 2 or witness[0][0] != witness[1][0] or witness[0][1] == witness[1][1]:
        raise AssertionError("Positional ambiguity witness failed")
    report = dict(model="synthetic_repeated_odor", people=0, animals=0, histories=len(trained),
                  legacy=legacy_bounds(groups), first_restart=before, second_restart=after,
                  second_restart_cases=len(next_archives), retrieval_status_checks=status_checks,
                  identical_positional_archive=dict(first_A_truth=[w[1] for w in witness],
                                                   sha256=hashlib.sha256(witness[0][0]).hexdigest()),
                  sample_sha256=hashlib.sha256(sample).hexdigest())
    return report, sample


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="command", required=True)
    cmd.add_parser("recall").add_argument("checkpoint", type=Path)
    cmd.add_parser("run").add_argument("--sample", type=Path)
    args = parser.parse_args()
    if args.command == "recall":
        reports = Episodes.load(args.checkpoint.read_bytes()).reports()
        output = {key: dict(status=status, reward=value)
                  for key, (status, value) in zip(LABELS, reports)}
    else:
        output, sample = run()
        if args.sample:
            args.sample.write_bytes(sample)
    print(json.dumps(output, indent=2, allow_nan=False))
