"""Compare early voltage, binary alpha power and eight-direction alpha on the same images."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.direction_replication import calibration, inputs, model_vectors, montage
from tools.held_direction import HEADER, REPETITIONS, read_ledger, write_predictions
from tools.recognition import fit_ridge, ridge_scores
from tools.recognition_objects import crossed_interval
from tools.spatial_encoding import early_features, meets_visual_target
from tools.spatial_iem import RIGHT
from tools.spatial_recall import measure, side
from tools.spatial_transfer import TARGET_CHANNELS, paired_window, target_files
from tools.study_direction import CONDITIONS, candidate_splits, isolated_features, paired_cohort

MARGINS = ("early_scalp", "early_ocular", "binary_alpha", "binary_alpha_ocular")
FIELDS = HEADER[:4] + list(MARGINS) + [f"alpha_{mode}_{k}" for mode in ("scalp", "ocular") for k in range(8)]


def trial_values(record, rows, channels, nscalp, bins, target):
    n = len(target)
    features = early_features(record, rows)
    paired = record["channels"]
    baseline = paired_window(record["data"], rows, paired[-2:], record["times"], -200, 0).mean(axis=-1)
    power, volts = isolated_features(record["data"], rows, channels, record["times"], 0, baseline)
    if not (power > 0).all():
        raise ValueError("Nonpositive alpha power")
    log_power = np.log(power[:, [channels.index(c) for c in paired]])
    features["binary_alpha"] = log_power[:, :8:2] - log_power[:, 1:8:2]
    features["binary_alpha_ocular"] = np.column_stack([log_power[:, -2:], volts])
    margins = [ridge_scores(fit_ridge(features[k][:n], target), features[k][n:]) for k in MARGINS]
    return np.column_stack([*margins, model_vectors(power, volts, nscalp, bins)])


def predict_person(args):
    person, cache, specs, fetch, source = args
    beh, eeg = target_files(cache, person, specs, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    times, channels, nscalp = montage(eeg, names, person)
    labels = list(eeg["chanLabels"])
    record = dict(times=times, data=eeg["data"], channels=[labels.index(k) for k in TARGET_CHANNELS])
    output = []
    for early, groups, _ in candidate_splits(names, beh["cond"], source).values():
        train, bins = calibration(early, beh["presented"], eeg["artifactIndCleaned"])
        if len(set(bins)) != 8:
            return []
        scores = trial_values(record, np.r_[train, groups.ravel()], channels, nscalp, bins, side(beh["presented"][train]))
        for idx, rep, values in zip(groups.ravel(), np.tile(REPETITIONS, len(groups)), scores):
            output.append((person, names[idx], rep, idx, *values))
    return output


def decisions(group_means):
    predictions = {k: (group_means[:, j] >= 0).astype(int) for j, k in enumerate(MARGINS)}
    scalp, eye = np.hsplit(group_means[:, len(MARGINS):], 2)
    predictions["direction_alpha"] = np.isin(scalp.argmax(axis=1), RIGHT).astype(int)
    predictions["direction_alpha_ocular"] = np.isin(eye.argmax(axis=1), RIGHT).astype(int)
    return predictions


def evaluate(data, catalog):
    y, ids, items = (data[k] for k in ("side", "subject", "item"))
    strata = dict.fromkeys(catalog, "ring")
    reference_pairs = (("early_scalp", "direction_alpha"), ("early_scalp", "binary_alpha"),
                       ("binary_alpha", "direction_alpha"), ("early_scalp", "early_ocular"),
                       ("binary_alpha", "binary_alpha_ocular"), ("direction_alpha", "direction_alpha_ocular"))
    conditions = {}
    for condition in CONDITIONS:
        pred = decisions(data[condition])
        scores, comparisons = {}, {}
        for name, guess in pred.items():
            m = measure(y, guess, ids)
            scores[name] = dict(accuracy=m["macro_balanced_accuracy"], confusion=m["pooled_confusion"],
                                interval_95=crossed_interval(y, guess, ids, items, strata, catalog)["percentile_95"])
        for first, second in reference_pairs:
            gain = scores[first]["accuracy"] - scores[second]["accuracy"]
            ci = crossed_interval(y, pred[first], ids, items, strata, catalog, baseline_predictions=pred[second])
            comparisons[f"{first}_minus_{second}"] = dict(gain=gain, paired_interval_95=ci["percentile_95"])
        conditions[condition] = dict(scores=scores, comparisons=comparisons)
    visible = conditions["study"]
    voltage = visible["scores"]["early_scalp"]
    main = visible["comparisons"]["early_scalp_minus_direction_alpha"]
    eye = visible["comparisons"]["early_scalp_minus_early_ocular"]
    return dict(conditions=conditions, visible_voltage_beats_direction_alpha=bool(main["paired_interval_95"][0] > 0),
                visible_voltage_passes_target=meets_visual_target(voltage["accuracy"], voltage["interval_95"][0],
                                                                 eye["paired_interval_95"][0]))


def score(cache, path, digest, fetch):
    ledger = read_ledger(path, digest, FIELDS)
    meta, data, catalog = paired_cohort(cache, ledger, digest, fetch)
    return dict(meta, **evaluate(data, catalog))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    predict = subs.add_parser("predict")
    assess = subs.add_parser("score")
    for cmd in (predict, assess):
        cmd.add_argument("cache", type=Path)
        cmd.add_argument("ledger", type=Path)
        cmd.add_argument("--fetch", action="store_true")
    predict.add_argument("--jobs", type=int, default=1)
    assess.add_argument("output", type=Path)
    assess.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "predict":
        print(write_predictions(inputs(args.cache, args.fetch), predict_person, FIELDS, args.ledger, args.jobs))
    else:
        if args.output.resolve() == args.ledger.resolve():
            parser.error("Use distinct prediction and result files")
        result = score(args.cache, args.ledger, args.sha256, args.fetch)
        args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
