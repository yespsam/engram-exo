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
from tools.recognition_objects import crossed_weights
from tools.spatial_recall import measure, side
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


def balanced_draws(y, pred, ids, items, catalog, draws):
    """Share each crossed resample across all model/window decisions."""
    hits = (pred == y[:, None]).astype(int)
    return crossed_hit_draws(y, hits, ids, items, catalog, draws)


def crossed_hit_draws(y, hits, ids, items, catalog, draws):
    """Resample per-trial hit totals, balancing sides within person and then people."""
    people = np.unique(ids)
    column = {item: i for i, item in enumerate(catalog)}
    cols = np.array([column[i] for i in items])
    if len(set(zip(ids, cols))) != len(y):
        raise ValueError("Expected one group per person and item")
    pw, iw = crossed_weights(len(people), column, dict.fromkeys(catalog, "ring"), draws)
    total = np.zeros((draws, hits.shape[1]))
    denominator = np.zeros(draws)
    for j, person in enumerate(people):
        valid = np.ones(draws, dtype=bool)
        recalls = np.zeros_like(total)
        for cls in (0, 1):
            mask = (ids == person) & (y == cls)
            w = iw[:, cols[mask]]
            n = w.sum(axis=1)
            valid &= n > 0
            recalls += (w @ hits[mask]) / np.maximum(n[:, None], 1)
        weight = pw[:, j] * valid
        total += weight[:, None] * recalls * .5
        denominator += weight
    keep = denominator > 0
    if not keep.any():
        raise ValueError("No evaluable bootstrap draws")
    return total[keep] / denominator[keep, None]


def evaluate(data, catalog, draws=100000):
    y, ids, items = (data[k] for k in ("side", "subject", "item"))
    predictions = np.column_stack([data[c] >= 0 for c in CONDITIONS]).astype(int)
    boot = balanced_draws(y, predictions, ids, items, catalog, draws)
    axes = (len(CONDITIONS), len(STARTS), len(SIGNALS))
    boot = boot.reshape(-1, *axes)
    evaluate_point = [measure(y, pred, ids)["macro_balanced_accuracy"] for pred in predictions.T]
    point = np.array(evaluate_point).reshape(axes)
    conditions = {}
    for c, condition in enumerate(CONDITIONS):
        windows = {}
        for j, start in enumerate(STARTS):
            windows[str(start)] = {k: dict(accuracy=point[c, j, m],
                                           interval_95=np.quantile(boot[:, c, j, m], [.025, .975]).tolist())
                                   for m, k in enumerate(("scalp", "ocular"))}
        conditions[condition] = windows

    # Four late windows, each tested against chance, its own ocular control and early recall.
    n_checks = 3 * (len(STARTS) - 1)
    tail = .05 / (2 * n_checks)
    c = tuple(CONDITIONS).index("recall")

    def summary(value, sample):
        return dict(estimate=value, interval_95=np.quantile(sample, [.025, .975]).tolist(),
                    family_interval=np.quantile(sample, [tail, 1 - tail]).tolist())

    late = {}
    for j, start in enumerate(STARTS[1:], 1):
        head = point[c, j, 0]
        sample = boot[:, c, j, 0]
        accuracy = summary(head, sample)
        over_eye = summary(head - point[c, j, 1], sample - boot[:, c, j, 1])
        over_early = summary(head - point[c, 0, 0], sample - boot[:, c, 0, 0])
        passed = (accuracy["family_interval"][0] > .5 and over_eye["family_interval"][0] > 0
                  and over_early["family_interval"][0] > 0)
        late[str(start)] = dict(scalp=accuracy, scalp_minus_eye=over_eye, scalp_minus_early=over_early,
                                meets_delayed_criteria=bool(passed))
    return dict(window_starts_ms=list(STARTS), window_length_ms=300, bootstrap_draws=draws,
                usable_draws=len(boot), seed=519, family_comparisons=n_checks, family_tail=tail,
                conditions=conditions, delayed_tests=late,
                supported_starts_ms=[int(k) for k, v in late.items() if v["meets_delayed_criteria"]])


def score(cache, path, digest, fetch):
    ledger = read_ledger(path, digest, FIELDS)
    meta, data, catalog = paired_cohort(cache, ledger, digest, fetch)
    return dict(meta, **evaluate(data, catalog))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    train = subs.add_parser("fit")
    project = subs.add_parser("predict")
    assess = subs.add_parser("score")
    for command in (train, project, assess):
        command.add_argument("cache", type=Path)
        command.add_argument("--fetch", action="store_true")
    for command in (train, project):
        command.add_argument("models", type=Path)
        command.add_argument("--jobs", type=int, default=1)
    project.add_argument("ledger", type=Path)
    project.add_argument("--model-sha256", required=True)
    assess.add_argument("ledger", type=Path)
    assess.add_argument("output", type=Path)
    assess.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "fit":
        print(fit(args.cache, args.models, args.jobs, args.fetch))
    elif args.command == "predict":
        print(predict(args.cache, args.models, args.model_sha256, args.ledger, args.jobs, args.fetch))
    else:
        if args.output.resolve() == args.ledger.resolve():
            parser.error("Choose distinct prediction and result files")
        report = score(args.cache, args.ledger, args.sha256, args.fetch)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
