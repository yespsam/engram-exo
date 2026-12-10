"""Independent integer replay and sealed scoring for the two fly-choice seed batches."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[1]
BATCHES = ("initial", "replication")
N = 256
TRIALS = 32
MODEL_HASH = "93a218e47afd1fd17b2bf546663a9673212a5b878080d635ba9d95203a69a7bf"
MODEL = "site/community/fly-choice-v1.mjs"
SOURCES = (MODEL, "docs/FLY_CHOICE_SEEDS_PROTOCOL.md", "tools/fly_choice_seeds.mjs", "tools/fly_choice_seeds.py")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def compact(value):
    return json.dumps(value, separators=(",", ":"), allow_nan=False)


def seeds():
    plan = {batch: [int.from_bytes(sha256(f"engram-exo/fly-choice-seeds/v1/{batch}/{i}".encode()).digest()[:4], "big")
                    for i in range(N)] for batch in BATCHES}
    unique = set(plan["initial"] + plan["replication"])
    check(len(unique) == 2 * N and 455378677 not in unique, "Seed collision")
    return plan


def reference(seed):
    state = seed

    def draw():
        nonlocal state
        state = (1664525 * state + 1013904223) % (2**32)
        return state >> 16

    original = swapped = 0
    history = []
    for _ in range(16):
        first_a = draw() < 32768
        high, low = int(draw() < 49152), int(draw() < 16384)
        for odor in ("AB" if first_a else "BA"):
            a = odor == "A"
            reward, other = (high, low) if a else (low, high)
            # One octal digit encodes a visit: odor B bit, original food bit, partner food bit.
            history.append(str(4 * int(not a) + 2 * reward + other))
            sense = 1 if a else -1
            original = int(15 * original / 16) + sense * (2 * reward - 1) * 64
            swapped = int(15 * swapped / 16) + sense * (2 * other - 1) * 64
    return dict(seed=seed, history="".join(history), originalWeight=original,
                swapWeight=swapped, draws=[draw() for _ in range(TRIALS)])


def verify_run(decision, ref, condition):
    history = [dict(odor="B" if digit & 4 else "A", reward=(digit >> 1) & 1, otherReward=digit & 1)
               for digit in map(int, ref["history"])]
    w = ref["swapWeight"] if condition == "swap" else 0
    original_limit = 32768 + ref["originalWeight"] * 28
    changed_limit = 32768 + w * 28
    tests = [dict(draw=d, original="A" if d < original_limit else "B", changed="A" if d < changed_limit else "B")
             for d in ref["draws"]]
    original = "".join(r["original"] for r in tests)
    changed = "".join(r["changed"] for r in tests)
    check((original, changed) == (decision["original"], decision[condition]), "Choice mismatch")
    payload = dict(model="fly-choice/v1", condition=condition, seed=ref["seed"], training=16, history=history,
                   weights=dict(original=ref["originalWeight"], changed=w), test=tests,
                   summary=dict(trials=TRIALS, originalA=original.count("A"), changedA=changed.count("A")))
    check(sha256(compact(payload).encode()).hexdigest() == decision[condition + "Sha256"], "Run digest mismatch")


def bundle(base):
    source_hashes = {name: sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}
    check(source_hashes[MODEL] == MODEL_HASH, "Model revision differs from protocol")
    files = {f"{batch}-{kind}.jsonl": (base / f"{batch}-{kind}.jsonl").read_bytes()
             for batch in BATCHES for kind in ("decisions", "references")}
    receipt = dict(sourceSha256=source_hashes, fileSha256={k: sha256(v).hexdigest() for k, v in files.items()})
    return receipt, files


def batch_score(batch, files, expected_seeds):
    def rows(kind):
        values = [json.loads(line) for line in files[f"{batch}-{kind}.jsonl"].splitlines()]
        check([r["seed"] for r in values] == expected_seeds, "Missing, reordered or duplicate seeds")
        return values

    deltas, reverse = [], []
    totals = Counter()
    first_tie = {}
    counts = {sign: dict(positive=0, zero=0, negative=0) for sign in ("negative", "zero", "positive")}
    for decision, ref in zip(rows("decisions"), rows("references")):
        check(ref == reference(ref["seed"]), "Sealed reference replay mismatch")
        for condition in ("swap", "empty"):
            verify_run(decision, ref, condition)
        for k in ("original", "swap", "empty"):
            totals[k] += decision[k].count("A")
        pairs = list(zip(decision["swap"], decision["empty"]))
        a_to_b, b_to_a = pairs.count(("A", "B")), pairs.count(("B", "A"))
        delta = decision["empty"].count("A") - decision["swap"].count("A")
        check(delta == b_to_a - a_to_b, "Net change mismatch")
        w = ref["swapWeight"]
        lo, hi = sorted((32768, 32768 + 28*w))
        hits = sum(lo <= d < hi for d in ref["draws"])
        check(hits == a_to_b + b_to_a, "Threshold interval mismatch")
        totals["aToB"] += a_to_b
        totals["bToA"] += b_to_a
        sign = "negative" if w < 0 else "positive" if w > 0 else "zero"
        counts[sign]["positive" if delta > 0 else "negative" if delta < 0 else "zero"] += 1
        if delta == 0:
            reason = "equalThresholds" if lo == hi else "noDrawInGap"
            totals[reason] += 1
            first_tie.setdefault(reason, dict(seed=ref["seed"], weight=w, swapA=decision["swap"].count("A"),
                                              lowInclusive=lo, highExclusive=hi))
        if delta < 0:
            reverse.append(dict(seed=ref["seed"], weight=w, delta=delta))
        deltas.append(delta)
    pos, ties, neg = sum(d > 0 for d in deltas), deltas.count(0), len(reverse)
    five = sum(d >= 5 for d in deltas)
    check(pos + ties + neg == N and totals["equalThresholds"] + totals["noDrawInGap"] == ties, "Totals mismatch")
    return dict(seeds=N, trialsPerSeed=TRIALS, meanA={k:totals[k]/N for k in ("original","swap","empty")},
                positive=pos, tied=ties, negative=neg, atLeastFive=five,
                meanDelta=mean(deltas), medianDelta=median(deltas), minDelta=min(deltas), maxDelta=max(deltas),
                aToB=totals["aToB"], bToA=totals["bToA"], bySwapWeight=counts,
                ties={k:totals[k] for k in ("equalThresholds","noDrawInGap")}, firstTie=first_tie,
                reversedSeeds=reverse, deltaHistogram=dict(sorted(Counter(deltas).items())),
                majorityPositive=pos > N//2, majorityAtLeastFive=five > N//2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="stage", required=True)
    commands.add_parser("references").add_argument("batch", choices=BATCHES)
    commands.add_parser("seal").add_argument("base", type=Path)
    scorer = commands.add_parser("score")
    scorer.add_argument("base", type=Path)
    scorer.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    plan = seeds()
    if args.stage == "references":
        for seed in plan[args.batch]:
            print(compact(reference(seed)))
        return
    receipt, files = bundle(args.base)
    if args.stage == "seal":
        output = receipt
    else:
        check(receipt == json.loads(args.receipt.read_bytes()), "Sealed hashes differ")
        batches = {b:batch_score(b, files, plan[b]) for b in BATCHES}
        output = dict(model="fly-choice/v1", origin="synthetic_project_experiment", batches=batches,
                      bothMajorityPositive=all(b["majorityPositive"] for b in batches.values()),
                      bothMajorityAtLeastFive=all(b["majorityAtLeastFive"] for b in batches.values()))
    print(json.dumps(output, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
