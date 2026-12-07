"""Can both descendants finish the same already-started game task?"""
import json
from collections import Counter, defaultdict
from itertools import product

from tools.continuity_fork import start_reader
from tools.game_save import Character, before_save, encode
from tools.wave_archive import nor_roundtrip


CAMPS = (0, 1, 2, 3)
CONDITIONS = ("complete", "parity", "missing", "moved_position", "different_flag")


def wait_for_flag(player, position):
    flag = yield position
    destination = (position + flag) % len(CAMPS)
    player = player.remember(f"map_delivered_at_{destination}", 0, player.mood)
    yield destination, player.save("complete")


def depart(player, start, steps):
    for _ in range(steps):
        start = (start + 1) % len(CAMPS)
    yield from wait_for_flag(player, start)


def checkpoint(player, position, condition):
    if condition not in CONDITIONS:
        raise ValueError("Unknown route condition")
    kind = condition if condition in ("missing", "parity") else "complete"
    value = {"missing": None, "parity": position % 2, "complete": position}[kind]
    if condition == "moved_position":
        value = (position + 1) % len(CAMPS)
    return nor_roundtrip(encode(dict(player=json.loads(player.save("complete")),
                                     kind=kind, value=value)))


def start_at_source(player, start, steps, condition):
    task = depart(player, start, steps)
    position = next(task)
    return task, position, checkpoint(player, position, condition)


def restore(blob):
    data = json.loads(blob)
    kind, value = data["kind"], data["value"]
    if kind == "missing" and value is None:
        positions = CAMPS
    elif kind == "parity" and type(value) is int and value in (0, 1):
        positions = CAMPS[value::2]
    elif kind == "complete" and type(value) is int and value in CAMPS:
        positions = (value,)
    else:
        raise ValueError("Invalid route state")
    player = Character.load(encode(data["player"]))
    tasks = [wait_for_flag(player, pos) for pos in positions]
    for task in tasks:
        next(task)
    return tasks


def destination_worker(channel, snapshot, writable):
    # The only trial inputs are anonymous checkpoint bytes, followed by one flag.
    with channel:
        tasks = []
        while True:
            action, payload = channel.recv()
            if action == "stop":
                return
            if action == "prepare" and not tasks:
                tasks = restore(payload)
                channel.send("ready")
            elif action == "flag" and tasks:
                channel.send([task.send(payload) for task in tasks])
                for task in tasks:
                    task.close()
                tasks = []
            else:
                raise ValueError("Expected a checkpoint followed by its flag")


def reference(start, steps, flag):
    # Independent game board: trace both sets of footsteps along the edges.
    next_camp = {0: 1, 1: 2, 2: 3, 3: 0}
    for _ in range(steps + flag):
        start = next_camp[start]
    return start


def register(inbox, name, destination, expected):
    if not inbox and destination == expected:
        inbox.append(name)


def verify_delivery(delivery, player):
    camp, data = delivery
    saved = Character.load(data)
    return (camp in CAMPS and saved.journal == player.journal + (f"map_delivered_at_{camp}",)
            and saved.trust == player.trust and saved.mood == player.mood)


def run():
    player = before_save(-1, True)
    groups = {k: defaultdict(Counter) for k in ("complete", "parity", "missing")}
    summaries = {k: Counter() for k in CONDITIONS}
    candidate_counts = {k: Counter() for k in CONDITIONS}
    wins = {"A_then_B": Counter(), "B_then_A": Counter()}
    examples = {}
    with start_reader(None, target=destination_worker) as (ask, _):
        for start, steps, flag in product(CAMPS, repeat=3):
            expected = reference(start, steps, flag)
            for condition in CONDITIONS:
                live_task, position, raw = start_at_source(player, start, steps, condition)
                if ask("prepare", raw) != "ready":
                    raise ValueError("Restored branch did not reach the waiting point")
                second_flag = (flag + 1) % 4 if condition == "different_flag" else flag
                a = live_task.send(flag)
                live_task.close()
                b = ask("flag", second_flag)
                candidates = sorted(camp for camp, _ in b)
                candidate_counts[condition][len(candidates)] += 1
                if not verify_delivery(a, player) or not all(verify_delivery(d, player) for d in b):
                    raise AssertionError("A possible completion lost or misrecorded an event")
                tally = summaries[condition]
                tally["trials"] += 1
                tally["live_correct"] += a[0] == expected
                own_expected = reference(start, steps, second_flag)
                tally["restored_set_contains_own_target"] += own_expected in candidates
                tally["restored_unique"] += len(candidates) == 1
                tally["restored_unique_correct_own_target"] += candidates == [own_expected]
                tally["both_unique_correct_for_own_flags"] += a[0] == expected and candidates == [own_expected]
                tally["identical_final_save"] += len(b) == 1 and a[1] == b[0][1]
                if condition == "moved_position":
                    tally["restored_one_camp_beyond_target"] += candidates == [reference(expected, 1, 0)]
                if condition in groups:
                    groups[condition][raw, second_flag][own_expected] += 1
                if condition == "complete":
                    deliveries = {"A": a[0], "B": b[0][0]}
                    for label, order in (("A_then_B", "AB"), ("B_then_A", "BA")):
                        inbox = []
                        for name in order:
                            register(inbox, name, deliveries[name], expected)
                        wins[label].update(inbox)
                if (start, steps, flag) == (1, 2, 1):
                    examples[condition] = dict(paused_camp=position, flags=[flag, second_flag],
                                               live_destination=a[0], restored_candidates=candidates)
    bounds = {k: dict(distinct_inputs=len(buckets),
                      best_single_guess_correct=sum(max(freq.values()) for freq in buckets.values()),
                      trials=sum(sum(freq.values()) for freq in buckets.values()))
              for k, buckets in groups.items()}
    return dict(source="deterministic_game", people=0, conditions=summaries,
                restored_candidate_counts=candidate_counts, forced_guess_bounds=bounds,
                single_inbox_winners=wins,
                example=dict(start=1, first_steps=2, by_condition=examples))


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
