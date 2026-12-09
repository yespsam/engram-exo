"""Verify the sealed allocation before scoring either equal-budget policy."""
import argparse
from collections import Counter
import json
from pathlib import Path

from engram.cartridge import atomic_write
from engram.retest_policy import final_label, selection
from tools.retry_score import load_sealed, outcome

SEEDS = (42011, 42012, 42013, 42014)
CONDITIONS = ("baseline", "bias", "dropout_run", "fade")


def decision(pair):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError("expected two half-readings")
    a, b = pair
    if a not in ("left", "right", None) or b not in ("left", "right", None) or (a is None) != (b is None):
        raise ValueError("invalid half-reading")
    if a is None:
        return "unknown", None
    return ("delivered", a) if a == b else ("retry", None)


def score_block(row, refs, seed):
    if len(row["first"]) != 60 or Counter(refs) != {"left": 30, "right": 30}:
        raise ValueError("invalid trial coverage")
    first = [decision(pair) for pair in row["first"]]
    statuses = [s for s, _ in first]
    second = {int(i): decision(pair)[1] for i, pair in row["second"].items()}
    if set(row["second"]) != {str(i) for i in set(row["priority"]) | set(row["random"])}:
        raise ValueError("retest signals do not match the union of the allocations")
    result = {}
    for policy in ("priority", "random"):
        chosen = selection(statuses, 20, seed, prioritize=policy == "priority")
        if row[policy] != chosen:
            raise ValueError("allocation differs from blinded selection")
        counts = dict(correct=0, wrong=0, undelivered=0, repeated_same_wrong=0, sends=len(first)+len(chosen))
        for i, (_, a) in enumerate(first):
            b = second[i] if i in chosen else None
            end = final_label(a, b)
            counts[outcome(end, refs[i])] += 1
            counts["repeated_same_wrong"] += int(a is not None and a == b and a != refs[i])
        result[policy] = counts
    return result


def score(rows, refs):
    if set(refs) != {str(seed) for seed in SEEDS} or set(rows) != {f"{c}-{s}" for s in SEEDS for c in CONDITIONS}:
        raise ValueError("incomplete or unexpected study blocks")
    totals, by_seed = {}, {}
    for c in CONDITIONS:
        sums = {p: Counter() for p in ("priority", "random")}
        for seed in SEEDS:
            block_id = f"{c}-{seed}"
            by_seed[block_id] = score_block(rows[block_id], refs[str(seed)], seed)
            for p, counts in by_seed[block_id].items():
                sums[p].update(counts)
        totals[c] = {p: dict(v, wrong_per_100_originals=round(100*v["wrong"]/240, 2)) for p,v in sums.items()}
    return dict(originals_per_condition=240, seeds=list(SEEDS), totals=totals, by_seed=by_seed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipt", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    result = score(*load_sealed(args.directory, args.receipt))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
