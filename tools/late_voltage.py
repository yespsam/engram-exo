"""Transfer early visual scalp and ocular models to fixed, later recall windows."""
import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.direction_replication import calibration, inputs
from tools.held_direction import HEADER, REPETITIONS, read_ledger, write_predictions
from tools.recognition import fit_ridge, ridge_scores
from tools.spatial_encoding import early_features
from tools.spatial_recall import side
from tools.spatial_transfer import TARGET_CHANNELS, target_files, target_grid
from tools.study_direction import CONDITIONS, candidate_splits, paired_cohort

STARTS = (100, 400, 700, 1000, 1300)
SIGNALS = ("early_scalp", "early_ocular")
FIELDS = HEADER[:4] + [f"{signal}_{start}" for start in STARTS for signal in SIGNALS]


def session(args):
    person, cache, specs, fetch, source = args
    beh, eeg = target_files(cache, person, specs, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    labels, times = target_grid(eeg, len(names), person)
    record = dict(times=times, data=eeg["data"], channels=[labels.index(k) for k in TARGET_CHANNELS])
    return record, names, candidate_splits(names, beh["cond"], source), beh, eeg


def fit_person(args):
    record, _, splits, beh, eeg = session(args)
    train, _ = calibration(splits["study"][0], beh["presented"], eeg["artifactIndCleaned"])
    target = side(beh["presented"][train])
    features = early_features(record, train)
    models = {}
    for k in SIGNALS:
        model = fit_ridge(features[k], target)
        models[k] = {name: value.tolist() for name, value in model.items()}
    return str(args[0]), models


def fit(cache, model_path, jobs, fetch):
    args = inputs(cache, fetch)
    if jobs == 1:
        subjects = dict(map(fit_person, args))
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            subjects = dict(pool.map(fit_person, args))
    bundle = dict(training_condition="study", training_window_ms=[100, 400], channels=TARGET_CHANNELS, subjects=subjects)
    payload = (json.dumps(bundle, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()
    with model_path.open("xb") as dest:
        dest.write(payload)
    return hashlib.sha256(payload).hexdigest()


def predict_person(args):
    files, models = args
    record, names, splits, _, _ = session(files)
    groups = np.concatenate([splits[cond][1] for cond in CONDITIONS])
    rows = groups.ravel()
    scores = []
    for start in STARTS:
        features = early_features(record, rows, window_start=start)
        scores.extend(ridge_scores(models[k], features[k]) for k in SIGNALS)
    return [(files[0], names[idx], rep, idx, *v) for idx, rep, v in
            zip(rows, np.tile(REPETITIONS, len(groups)), np.column_stack(scores))]


def predict(cache, model_path, model_sha, ledger, jobs, fetch):
    payload = model_path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != model_sha:
        raise ValueError("Frozen model digest differs")
    bundle = json.loads(payload)
    args = inputs(cache, fetch)
    subjects = bundle["subjects"]
    if (bundle["training_window_ms"] != [100, 400] or bundle["training_condition"] != "study"
            or bundle["channels"] != TARGET_CHANNELS or set(subjects) != {str(a[0]) for a in args}):
        raise ValueError("Unexpected model training window, montage or roster")
    tasks = []
    for a in args:
        models = {}
        for k, n_features in zip(SIGNALS, (12, 6)):
            model = {name: np.asarray(value, float) for name, value in subjects[str(a[0])][k].items()}
            if (set(model) != {"median", "mean", "scale", "center", "coef"}
                    or any(v.shape != (n_features,) or not np.isfinite(v).all() for v in model.values())
                    or np.any(model["scale"] <= 0)):
                raise ValueError("Invalid frozen ridge parameters")
            models[k] = model
        tasks.append((a, models))
    return write_predictions(tasks, predict_person, FIELDS, ledger, jobs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    train = subs.add_parser("fit")
    project = subs.add_parser("predict")
    for command in (train, project):
        command.add_argument("cache", type=Path)
        command.add_argument("models", type=Path)
        command.add_argument("--jobs", type=int, default=1)
        command.add_argument("--fetch", action="store_true")
    project.add_argument("ledger", type=Path)
    project.add_argument("--model-sha256", required=True)
    args = parser.parse_args()
    if args.command == "fit":
        print(fit(args.cache, args.models, args.jobs, args.fetch))
    else:
        print(predict(args.cache, args.models, args.model_sha256, args.ledger, args.jobs, args.fetch))
