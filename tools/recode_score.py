"""Verify both sealed batches, reconstruct semantic actions and apply the prospective gate."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.recode_policy import AUDITS, BATCHES, BUDGET, CONDITIONS, TRIALS, audit_selection, semantic
from engram.retest_policy import final_label, selection
from tools.retry_score import load_sealed, outcome

READS = {"LL": ("delivered", "left"), "RR": ("delivered", "right"), "--": ("unknown", None),
         "LR": ("retry", None), "RL": ("retry", None)}
OUTCOMES = ("correct", "wrong", "undelivered")
ARMS = ("A", "B", "C")
PAIRS = (("A", "B"), ("B", "C"), ("A", "C"))


def check_block(row, refs, seed):
    if len(row["first"]) != TRIALS or Counter(refs) != {"left": TRIALS // 2, "right": TRIALS // 2}:
        raise ValueError("original trial roster differs")
    codes = [*row["first"], *row["ordinary"].values(), *row["inverse"].values()]
    if any(code not in READS for code in codes):
        raise ValueError("invalid physical half-readings")
    digests = row["wave_sha256"]
    if (set(digests) != {"first", "ordinary_union", "ordinary_b", "inverse_c"}
            or not all(re.fullmatch("[0-9a-f]{64}", digest) for digest in digests.values())
            or digests["ordinary_b"] == digests["inverse_c"]):
        raise ValueError("physical waveform digests invalid or reversed evidence reused")
    statuses = [READS[code][0] for code in row["first"]]
    a = selection(statuses, BUDGET, seed, prioritize=True)
    reserved, b = audit_selection(statuses, BUDGET, AUDITS, seed)
    if (row["priority"], row["reserved"], row["audited"]) != (a, reserved, b):
        raise ValueError("allocation differs from blinded rule")
    if set(row["ordinary"]) != set(map(str, set(a) | set(b))) or set(row["inverse"]) != set(map(str, b)):
        raise ValueError("ordinary or reversed physical records differ from selected trials")


def score_block(row, refs, seed):
    check_block(row, refs, seed)
    counts, outcomes = {}, {}
    reserved = set(row["reserved"])
    for arm in ARMS:
        selected = set(row["priority"] if arm == "A" else row["audited"])
        reads = row["inverse"] if arm == "C" else row["ordinary"]
        count = Counter(dict(correct=0, wrong=0, undelivered=0, withdrew_correct=0, withdrew_wrong=0,
                             audit_withdrew_correct=0, audit_withdrew_wrong=0, sends=TRIALS + len(selected)))
        actions = []
        for i, (code, ref) in enumerate(zip(row["first"], refs)):
            first = READS[code][1]
            second = semantic(READS[reads[str(i)]][1], arm == "C") if i in selected else None
            final = final_label(first, second)
            result = outcome(final, ref)
            actions.append(result)
            count[result] += 1
            if first is not None and final is None:
                label = outcome(first, ref)
                count["withdrew_" + label] += 1
                if arm != "A" and i in reserved:
                    count["audit_withdrew_" + label] += 1
        counts[arm], outcomes[arm] = count, actions
    transitions = {f"{a}_to_{b}": Counter(f"{x}_to_{y}" for x, y in zip(outcomes[a], outcomes[b]))
                   for a, b in PAIRS}
    return counts, transitions


def evaluate(bias_arms, baseline_arms, corrected, originals):
    bias_a, bias_c = bias_arms["A"], bias_arms["C"]
    checks = dict(
        bias_fewer_wrong=100 * (bias_a["wrong"] - bias_c["wrong"]) >= 5 * originals,
        bias_correct_preserved=100 * (bias_a["correct"] - bias_c["correct"]) <= 2 * originals,
        baseline_wrong_bounded=100 * (baseline_arms["C"]["wrong"] - baseline_arms["A"]["wrong"]) <= 2 * originals,
        bias_some_wrong_corrected=corrected > 0,
    )
    return dict(checks=checks, passed=all(checks.values()))


def score(batch, rows, refs):
    seeds = BATCHES[batch]
    if set(rows) != {f"{c}-{s}" for s in seeds for c in CONDITIONS} or set(refs) != set(map(str, seeds)):
        raise ValueError("decision or intention blocks differ from protocol")
    totals, by_seed = {}, {}
    n = len(seeds) * TRIALS
    for condition in CONDITIONS:
        arms = {arm: Counter() for arm in ARMS}
        transitions = {f"{a}_to_{b}": Counter() for a, b in PAIRS}
        for seed in seeds:
            block_id = f"{condition}-{seed}"
            counts, cross = score_block(rows[block_id], refs[str(seed)], seed)
            by_seed[block_id] = counts
            for arm in ARMS:
                arms[arm].update(counts[arm])
            for name in transitions:
                transitions[name].update(cross[name])
        rates = {arm: {k: round(100 * arms[arm][k] / n, 3) for k in OUTCOMES} for arm in ARMS}
        differences = {f"{a}_to_{b}": {k: round(100 * (arms[b][k] - arms[a][k]) / n, 3) for k in OUTCOMES}
                       for a, b in PAIRS}
        totals[condition] = dict(arms=arms, per_100=rates, changes_per_100=differences, transitions=transitions)
    bias = totals["bias"]
    gate = evaluate(bias["arms"], totals["baseline"]["arms"], bias["transitions"]["A_to_C"]["wrong_to_correct"], n)
    return dict(originals_per_condition=n, seeds=list(seeds), totals=totals, gate=gate, by_seed=by_seed)


def report(directory, receipts):
    batches = {batch: score(batch, *load_sealed(directory / batch, receipts / batch / "receipt.json"))
               for batch in BATCHES}
    return dict(batches=batches, advance_to_episodes=all(b["gate"]["passed"] for b in batches.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipts", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    result = report(args.directory, args.receipts)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
