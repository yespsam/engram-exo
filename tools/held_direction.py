"""Freeze unlabeled direction responses, then score them against held-out recall angles."""
import argparse
import csv
import hashlib
import io
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from tools.direction_metrics import tuning_metrics
from tools.recognition_objects import crossed_interval
from tools.spatial_iem import RIGHT, SCALP, direction_channels, fixed_occurrences, held_trial_groups, total_power
from tools.spatial_recall import LOCK, eeg_grid, item_split, measure, read_day_two, side, source_file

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
    return write_predictions(inputs(cache, fetch), predict_person, HEADER, ledger, jobs)


def write_predictions(args, predict, header, ledger, jobs):
    if jobs == 1:
        tables = [predict(a) for a in args]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            tables = list(pool.map(predict, args))
    with ledger.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        for rows in tables:
            writer.writerows(rows)
    return hashlib.sha256(ledger.read_bytes()).hexdigest()


def read_ledger(path, expected_sha, header=HEADER):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha:
        raise ValueError("Saved prediction digest differs")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8")))
    if reader.fieldnames != header:
        raise ValueError("Unexpected frozen prediction schema")
    people = {}
    for row in reader:
        person, idx, rep = (int(row[k]) for k in (HEADER[0], HEADER[3], HEADER[2]))
        vectors = people.setdefault(person, {})
        values = np.array([float(row[k]) for k in header[4:]])
        if idx in vectors or not np.isfinite(values).all() or rep not in REPETITIONS or None in row:
            raise ValueError("Invalid or duplicated trial in prediction ledger")
        vectors[idx] = (row["object"], rep, values)
    return people


def check_frozen_trials(person, ledger, names, candidates):
    if set(ledger) != set(candidates.ravel()):
        raise ValueError(f"Missing or extra frozen trials for participant {person}")
    for rows in candidates:
        for idx, rep in zip(rows, REPETITIONS):
            if ledger[idx][:2] != (names[idx], rep):
                raise ValueError("Participant, object or repetition mismatch")


def scored_groups(args, ledger):
    person, cache, spec, fetch, train_items, test_items = args
    record = read_day_two(source_file(cache, person, spec, fetch))
    _, candidates = fixed_occurrences(record["names"], train_items, test_items, REPETITIONS)
    check_frozen_trials(person, ledger, record["names"], candidates)
    _, groups, _ = held_trial_groups(record, train_items, test_items, REPETITIONS)
    angles = record["angles"][groups]
    bins = record["position_bins"][groups[:, 0]]
    if not (np.floor(angles % 360 / 45) == bins[:, None]).all():
        raise ValueError("Inconsistent held-out angle bins")
    merged = [np.mean([ledger[idx][2] for idx in rows], axis=0) for rows in groups]
    return (np.full(len(groups), person), record["names"][groups[:, 0]], bins, side(angles[:, 0]), np.stack(merged))


def side_metrics(vectors, y, subjects, items, catalog):
    summed = (vectors[:, RIGHT].sum(axis=1) >= vectors[:, 2:6].sum(axis=1)).astype(int)
    peak = np.isin(vectors.argmax(axis=1), RIGHT).astype(int)
    sides = {}
    strata = dict.fromkeys(catalog, "ring")
    for name, pred in (("channel_sum", summed), ("peak_channel", peak)):
        sides[name] = dict(balanced_accuracy=measure(y, pred, subjects)["macro_balanced_accuracy"],
                           interval=crossed_interval(y, pred, subjects, items, strata, catalog))
    sides["peak_minus_sum"] = dict(gain=sides["peak_channel"]["balanced_accuracy"] - sides["channel_sum"]["balanced_accuracy"],
                                   interval=crossed_interval(y, peak, subjects, items, strata, catalog,
                                                             baseline_predictions=summed))
    return sides


def score(cache, path, expected_sha, fetch):
    ledger = read_ledger(path, expected_sha)
    args = inputs(cache, fetch)
    if set(ledger) != {p[0] for p in args}:
        raise ValueError("Prediction roster differs from the frozen source list")
    tables = [scored_groups(a, ledger[a[0]]) for a in args]
    subjects, items, bins, y, vectors = map(np.concatenate, zip(*tables))
    catalog = args[0][-1]
    columns = {item: i for i, item in enumerate(catalog)}
    indices = np.array([columns[item] for item in items])
    tuning = tuning_metrics(vectors, bins, subjects, indices, len(catalog))
    sides = side_metrics(vectors, y, subjects, items, catalog)
    return dict(dataset="Sutterer et al. 2019 experiment 1 day 2", ledger_sha256=expected_sha,
                frozen_trials=sum(map(len, ledger.values())), groups=len(y), people=len(ledger),
                items=len(set(items)), repetitions=list(REPETITIONS), tuning=tuning, sides=sides)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    predict = commands.add_parser("predict")
    evaluate = commands.add_parser("score")
    for command in (predict, evaluate):
        command.add_argument("cache", type=Path)
        command.add_argument("ledger", type=Path)
        command.add_argument("--fetch", action="store_true")
    predict.add_argument("--jobs", type=int, default=1)
    evaluate.add_argument("output", type=Path)
    evaluate.add_argument("--sha256", required=True, help="digest saved when the predictions were frozen")
    args = parser.parse_args()
    if args.command == "predict":
        print(freeze(args.cache, args.ledger, args.jobs, args.fetch))
    else:
        if args.output.resolve() == args.ledger.resolve():
            parser.error("Choose separate prediction and result files")
        report = score(args.cache, args.ledger, args.sha256, args.fetch)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
