"""Run or independently rescore a software receiver with post-start random cues."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from secrets import SystemRandom
from time import monotonic_ns, sleep

from engram.cartridge import atomic_write
from tools.continuity_fork import start_reader

ROUNDS = 64
WAIT_NS = 60_000_000
HISTORY = {"history": "before-the-challenge"}


def ready(readers):
    for ask in readers:
        if ask("read", ["history"]) != [HISTORY["history"]]:
            raise RuntimeError("Receiver did not return the common history")


def collect(readers, now):
    ready(readers)
    phase = {"ready_ns": now(), "rows": []}
    rng = SystemRandom()
    for index in range(ROUNDS):
        keys = [f"{index}/{symbol}" for symbol in "ABCD"]
        draw = now()
        sides = [rng.randrange(2) for _ in keys]
        for ask in readers:
            ask("write", dict(zip(keys, sides)))
        acknowledged = now()
        sleep(WAIT_NS / 1e9)
        query_time = now()
        query = rng.sample(range(4), 2)
        replies = [ask("read", [keys[i] for i in query]) for ask in readers]
        phase["rows"].append(dict(sides=sides, query=query, replies=replies,
                                  times_ns=[draw, acknowledged, query_time, now()]))
    return phase


def tape_bytes(warmup):
    return bytes(2 * row["replies"][0][0] + row["replies"][0][1] for row in warmup["rows"])


def run():
    origin = monotonic_ns()

    def now():
        return monotonic_ns() - origin

    with start_reader(json.dumps(HISTORY)) as (warm, _):
        warmup = collect([warm], now)
    tape = tape_bytes(warmup)
    digest = sha256(tape).hexdigest()
    sealed = now()

    launch = now()
    with start_reader("{}") as (original, original_pid):
        original("write", HISTORY)
        with start_reader(original("snapshot")) as (replica, replica_pid):
            if replica_pid == original_pid:
                raise RuntimeError("Two distinct live processes are required")
            live = collect([original, replica], now)
    # The old tape is immutable and indexed only by ordinal position.
    return dict(version=1, warmup=warmup, sealed_ns=sealed, tape_sha256=digest,
                launch_ns=launch, live=live, replay=list(tape))


def score_phase(phase, lower_bound, workers):
    rows = phase["rows"]
    previous = phase["ready_ns"]
    if previous < lower_bound or len(rows) != ROUNDS:
        raise ValueError("Phase readiness or trial count is inconsistent")
    correct = [0] * workers
    expected = []
    for row in rows:
        draw, acknowledged, query_time, answered = row["times_ns"]
        if not previous <= draw <= acknowledged <= query_time <= answered:
            raise ValueError("Challenge timestamps are out of order")
        if query_time - acknowledged < WAIT_NS:
            raise ValueError("Query was generated too early")
        previous = answered
        bits, query, replies = row["sides"], row["query"], row["replies"]
        if len(bits) != 4 or any(type(b) is not int or b not in (0, 1) for b in bits):
            raise ValueError("Invalid random assignments")
        if (len(query) != 2 or len(set(query)) != 2
                or any(type(i) is not int or i not in range(4) for i in query)):
            raise ValueError("Query must contain two distinct symbols")
        if len(replies) != workers or any(len(pair) != 2 or any(
                type(b) is not int or b not in (0, 1) for b in pair) for pair in replies):
            raise ValueError("Incomplete response")
        wanted = [bits[i] for i in query]
        expected.append(2 * wanted[0] + wanted[1])
        for i, pair in enumerate(replies):
            correct[i] += int(pair == wanted)
    return previous, expected, correct


def score(record):
    if record["version"] != 1:
        raise ValueError("Unknown transcript format")
    last, _, warm_scores = score_phase(record["warmup"], 0, 1)
    if not last <= record["sealed_ns"] <= record["launch_ns"]:
        raise ValueError("Tape must be sealed before live receivers start")
    tape = tape_bytes(record["warmup"])
    if sha256(tape).hexdigest() != record["tape_sha256"] or list(tape) != record["replay"]:
        raise ValueError("Replay differs from the sealed warmup answers")
    _, expected, active = score_phase(record["live"], record["launch_ns"], 2)
    replay_hits = sum(a == b for a, b in zip(expected, tape))
    same = sum(row["replies"][0] == row["replies"][1] for row in record["live"]["rows"])
    passed = active == [ROUNDS, ROUNDS] and same == ROUNDS and replay_hits <= ROUNDS // 2
    return dict(rounds=ROUNDS, warmup_hits=warm_scores[0], original_hits=active[0],
                replica_hits=active[1], identical_replies=same, replay_hits=replay_hits,
                live_answer_counts=dict(sorted(Counter(expected).items())), passed=passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--verify", action="store_true", help="rescore an existing transcript")
    args = parser.parse_args()
    if args.verify:
        record = json.loads(args.record.read_bytes())
    else:
        record = run()
        atomic_write(args.record, (json.dumps(record, separators=(",", ":")) + "\n").encode())
    print(json.dumps(score(record), indent=2))
