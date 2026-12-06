"""Freeze unlabeled direction responses, then score them against held-out recall angles."""
import argparse
import csv
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from tools.spatial_iem import SCALP, direction_channels, fixed_occurrences, total_power
from tools.spatial_recall import LOCK, eeg_grid, item_split, side, source_file

REPETITIONS = (5, 6, 7)
HEADER = ["subject", "object", "repetition", "source_index_zero_based", *(f"channel_{i}" for i in range(8))]


def inputs(cache, fetch):
    specs = json.loads(LOCK.read_text())
    split = json.loads((LOCK.parents[1] / "docs/spatial-recall-result.json").read_text())
    train, test = split["train_items"], split["test_items"]
    cache.mkdir(parents=True, exist_ok=True)
    return [(p, cache, specs[str(p)], fetch, train, test) for p in sorted(map(int, specs))]


def predict_person(args):
    person, cache, spec, fetch, train_items, test_items = args
    mat = loadmat(source_file(cache, person, spec, fetch), simplify_cells=True, variable_names=["eeg", "beh"])
    eeg, beh = mat["eeg"], mat["beh"]
    labels, times = eeg_grid(eeg)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    if set(labels[:20]) != set(SCALP) or item_split(names) != (train_items, test_items):
        raise ValueError("Unexpected scalp montage or object partition")
    train, groups = fixed_occurrences(names, train_items, test_items, REPETITIONS)
    angles = beh["pChan"][train]
    keep = (eeg["arf"]["artIndCleaned"][train] == 0) & (side(angles) >= 0)
    train = train[keep]
    bins = beh["cChan"][train].astype(int) - 1
    if not np.array_equal(bins, np.floor(angles[keep] % 360 / 45)):
        raise ValueError("Unexpected calibration bins")
    record = dict(times=times, data=eeg["data"])
    power = total_power(record, np.r_[train, groups.ravel()], list(range(20)), pre_response=True)
    vectors = direction_channels(power[:len(train)], bins, power[len(train):])
    if not np.isfinite(vectors).all():
        raise ValueError("Non-finite held-out direction response")
    return [(person, names[idx], rep, idx, *v) for idx, rep, v in
            zip(groups.ravel(), np.tile(REPETITIONS, len(groups)), vectors)]


def freeze(cache, ledger, jobs, fetch):
    args = inputs(cache, fetch)
    if jobs == 1:
        tables = [predict_person(a) for a in args]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            tables = list(pool.map(predict_person, args))
    with ledger.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(HEADER)
        for rows in tables:
            writer.writerows(rows)
    return hashlib.sha256(ledger.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    predict = commands.add_parser("predict")
    predict.add_argument("cache", type=Path)
    predict.add_argument("ledger", type=Path)
    predict.add_argument("--fetch", action="store_true")
    predict.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    print(freeze(args.cache, args.ledger, args.jobs, args.fetch))
