"""Learn and transfer synthetic odor associations and order across a process restart."""
import argparse
import hashlib
import json
import random
from collections import Counter
from itertools import combinations, permutations, product
from pathlib import Path

from tools.continuity_fork import start_reader
from tools.game_save import encode
from tools.wave_archive import nor_roundtrip


N_CHANNELS = 64
NAMES = "ABCDE"
PAIRS = tuple(combinations(range(4), 2))
CONDITIONS = ("complete", "weights_only", "order_only", "empty", "other_history")
SCHEMA = "exo-odor-memory/1"


def codebook():
    rng = random.Random(8124)
    return tuple(tuple(sorted(rng.sample(range(N_CHANNELS), 8))) for _ in NAMES)


CUES = codebook()


class Memory:
    def __init__(self, weights=None, slots=None):
        self.weights = [0] * N_CHANNELS if weights is None else list(weights)
        self.slots = [] if slots is None else [tuple(slot) for slot in slots]

    def experience(self, cue, outcome):
        self.slots.append(tuple(cue))
        for channel in cue:
            self.weights[channel] += outcome

    def association(self, cue):
        total = sum(self.weights[c] for c in cue)
        if abs(total) < 4:
            return None
        return 1 if total > 0 else -1

    def position(self, cue):
        scores = [len(set(cue).intersection(slot)) for slot in self.slots]
        best = max(scores, default=0)
        if best < 4 or scores.count(best) != 1:
            return None
        return scores.index(best)

    def answers(self, masked=False):
        positions = [self.position(cue) for cue in CUES[:4]]
        sequence = []
        for i, j in PAIRS:
            a, b = positions[i], positions[j]
            sequence.append(None if a is None or b is None or a == b else a < b)
        result = dict(association=[self.association(cue) for cue in CUES[:4]],
                      order=sequence, novel=[self.association(CUES[4])])
        if masked:
            result["masked_association"] = [self.association(cue[:j] + cue[j + 1:])
                                            for cue in CUES[:4] for j in range(len(cue))]
        return result

    def save(self, condition="complete"):
        if condition not in CONDITIONS[:4]:
            raise ValueError("Unknown checkpoint layout")
        data = {"schema": SCHEMA}
        if condition in ("complete", "weights_only"):
            data["weights"] = self.weights
        if condition in ("complete", "order_only"):
            data["slots"] = self.slots
        return encode(data)

    @classmethod
    def load(cls, raw):
        data = json.loads(raw)
        if (not isinstance(data, dict) or data.get("schema") != SCHEMA
                or data.keys() - {"schema", "weights", "slots"}):
            raise ValueError("Invalid or nonanonymous memory checkpoint")
        if "weights" in data and (not isinstance(data["weights"], list)
                or len(data["weights"]) != N_CHANNELS or any(type(w) is not int for w in data["weights"])):
            raise ValueError("Expected 64 integer associative weights")
        if "slots" in data:
            if not isinstance(data["slots"], list):
                raise ValueError("Invalid temporal slots")
            for slot in data["slots"]:
                if (not isinstance(slot, list) or len(slot) != 8
                        or any(type(i) is not int or not 0 <= i < N_CHANNELS for i in slot)
                        or len(set(slot)) != 8):
                    raise ValueError("Invalid cue trace")
        return cls(data.get("weights"), data.get("slots"))


def trainer_worker(channel, snapshot, writable):
    with channel:
        while True:
            action, events = channel.recv()
            if action == "stop":
                return
            if action != "train":
                raise ValueError("Expected experiences from the experimental environment")
            memory = Memory()
            for cue, outcome in events:
                memory.experience(cue, outcome)
            channel.send((memory.answers(), {k: memory.save(k) for k in CONDITIONS[:4]}))


def reader_worker(channel, snapshot, writable):
    with channel:
        while True:
            action, payload = channel.recv()
            if action == "stop":
                return
            if action != "recall":
                raise ValueError("The recipient only accepts a checkpoint")
            channel.send(Memory.load(payload).answers(masked=True))


def expected(rewarded, order):
    association = [1 if odor in rewarded else -1 for odor in range(4)]
    return dict(association=association, order=[order.index(i) < order.index(j) for i, j in PAIRS],
                novel=[None], masked_association=[val for val in association for _ in range(8)])


def grade(want, got):
    if want == got:
        return "correct"
    return "unknown" if got is None else "wrong"


def accumulate(table, truth, answers):
    for label, values in answers.items():
        if len(values) != len(truth[label]):
            raise ValueError("Incomplete quiz")
        table.setdefault(label, Counter()).update(grade(w, g) for w, g in zip(truth[label], values))


def run():
    histories = list(product(combinations(range(4), 2), permutations(range(4))))
    learned = {}
    with start_reader(None, target=trainer_worker) as (train, _):
        for rewarded, order in histories:
            events = [(CUES[i], 1 if i in rewarded else -1) for i in order]
            learned[rewarded, order] = train("train", events)
    # start_reader joins the source and verifies its zero exit status on leaving the block.
    # No feedback or list of training events goes to the recipient.
    results = {condition: {} for condition in ("source", *CONDITIONS)}
    checks = Counter()
    sample_key = ((0, 2), (2, 0, 3, 1))
    sample = None
    with start_reader(None, writable=False, target=reader_worker) as (recall, _):
        for rewarded, order in histories:
            source, states = learned[rewarded, order]
            truth = expected(rewarded, order)
            accumulate(results["source"], truth, source)
            other = tuple(i for i in range(4) if i not in rewarded), tuple(reversed(order))
            transfers = dict(states, other_history=learned[other][1]["complete"])
            for condition, state in transfers.items():
                recovered = nor_roundtrip(state)
                answers = recall("recall", recovered)
                accumulate(results[condition], truth, answers)
                if condition == "complete":
                    for label, original in source.items():
                        for w, before, after in zip(truth[label], original, answers[label]):
                            checks["intact_answers_compared"] += 1
                            checks["unchanged"] += before == after
                            if w == before:
                                checks["source_correct"] += 1
                                checks["source_correct_retained"] += before == after
                            checks["new_wrong_attributions"] += after is not None and after != w and before != after
                    if (rewarded, order) == sample_key:
                        sample = recovered
    distinct = [len({learned[r, seq][1]["weights_only"] for seq in permutations(range(4))})
                for r in combinations(range(4), 2)]
    return dict(source="synthetic_odor_learning", people=0, animals=0, histories=len(histories),
                cue_seed=8124, scores=results, complete_vs_source=checks,
                complete_transfer_pass=(checks["source_correct_retained"] == checks["source_correct"]
                                        and checks["source_correct"] > 0 and checks["new_wrong_attributions"] == 0),
                distinct_weight_archives_per_assignment=distinct,
                sample=dict(rewarded=[NAMES[i] for i in sample_key[0]],
                            encounter_order=[NAMES[i] for i in sample_key[1]],
                            bytes=len(sample), sha256=hashlib.sha256(sample).hexdigest())), sample


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    study = commands.add_parser("run")
    study.add_argument("--sample", type=Path, help="Write an anonymous example checkpoint")
    read = commands.add_parser("recall")
    read.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    if args.command == "run":
        output, raw = run()
        if args.sample is not None:
            args.sample.write_bytes(raw)
    else:
        answers = Memory.load(args.checkpoint.read_bytes()).answers()
        output = dict(association=dict(zip(NAMES[:4], answers["association"])),
                      first_before_second={NAMES[i]+NAMES[j]: v for (i,j),v in zip(PAIRS, answers["order"])},
                      unseen_E=answers["novel"][0])
    print(json.dumps(output, indent=2, allow_nan=False))
