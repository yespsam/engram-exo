"""Seal physical half-readings from ordinary and inverse-code synthetic transmissions."""
import argparse
from pathlib import Path

import numpy as np

from engram.paired_packets import readout
from engram.recode_policy import AUDITS, BATCHES, BUDGET, CONDITIONS, TRIALS, audit_selection
from engram.retest_policy import selection
from tools.budget_stress import calibration, seal, signal, wave_hash
from tools.retry_simulation import LABEL, decode


def physical_code(row):
    symbols = {"left": "L", "right": "R", None: "-"}
    return "".join(symbols[row["readings"][half]] for half in ("first", "last"))


def block(seed, bits, condition, cal):
    trials = list(range(len(bits)))
    gap = int(np.random.default_rng([seed, 3]).integers(len(bits) - 5))
    first = [signal(bits, seed, i, 1, condition, gap) for i in trials]
    first_rows = decode(cal, first)
    statuses = [readout(row, "agreement")[1] for row in first_rows]
    a = selection(statuses, BUDGET, seed, prioritize=True)
    audits, b = audit_selection(statuses, BUDGET, AUDITS, seed)
    union = sorted(set(a) | set(b))
    ordinary = {i: signal(bits, seed, i, 2, condition, gap) for i in union}
    reverse_bits = [1 - bit for bit in bits]
    inverse = [signal(reverse_bits, seed, i, 2, condition, gap) for i in b]
    normal_rows = decode(cal, list(ordinary.values()))
    inverse_rows = decode(cal, inverse)
    return dict(id=f"{condition}-{seed}", first=list(map(physical_code, first_rows)),
                priority=a, audited=b, reserved=audits,
                ordinary=dict(zip(union, map(physical_code, normal_rows))),
                inverse=dict(zip(b, map(physical_code, inverse_rows))),
                wave_sha256=dict(first=wave_hash(trials, first), ordinary_union=wave_hash(union, ordinary.values()),
                                 ordinary_b=wave_hash(b, [ordinary[i] for i in b]), inverse_c=wave_hash(b, inverse)))


def predict(batch, out):
    cal = calibration()
    rows, references = [], {}
    for seed in BATCHES[batch]:
        bits = np.random.default_rng([seed, 1]).permutation([0, 1] * (TRIALS // 2)).tolist()
        references[str(seed)] = [LABEL[bit] for bit in bits]
        for condition in CONDITIONS:
            rows.append(block(seed, bits, condition, cal))
    seal(out, rows, references)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("batch", choices=BATCHES)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    predict(args.batch, args.output)
