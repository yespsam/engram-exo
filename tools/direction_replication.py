"""Predict held-out recall directions from separate scalp and ocular recordings in experiment 2."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.direction_metrics import tuning_with_draws
from tools.held_direction import HEADER, REPETITIONS, check_frozen_trials, read_ledger, side_metrics, write_predictions
from tools.recognition_objects import crossed_interval
from tools.recognition import fit_ridge, ridge_scores
from tools.spatial_iem import direction_channels, fixed_occurrences, held_trial_groups, total_power
from tools.spatial_recall import measure, side
from tools.spatial_transfer import SOURCE_RESULT, TARGET_LOCK, read_target, target_files, target_grid

MODES = ("scalp", "ocular")
FIELDS = HEADER[:4] + [f"{mode}_{i}" for mode in MODES for i in range(8)]
SCALP = set("Fp1 Fz F3 F7 CP5 FC5 FC1 C3 PO3 PO7 CP1 Pz P3 P7 O1 Oz O2 P4 P8 PO8 CP2 Cz C4 PO4 CP6 FC6 FC2 F4 F8 Fp2".split())


def inputs(cache, fetch):
    source = json.loads(SOURCE_RESULT.read_text())
    specs = json.loads(TARGET_LOCK.read_text())
    cache.mkdir(parents=True, exist_ok=True)
    return [(p, cache, specs[str(p)], fetch, source) for p in sorted(map(int, specs))]


def occurrences(names, condition, source, trial_condition=2):
    trials = np.flatnonzero(condition == trial_condition)
    if not np.isin(condition, [1, 2]).all():
        raise ValueError("Invalid recall condition")
    catalog = set(names[trials])
    train = sorted(catalog.intersection(source["train_items"]))
    test = sorted(catalog.intersection(source["test_items"]))
    if (len(train), len(test), len(catalog)) != (39, 41, 80):
        raise ValueError("Unexpected object partition")
    early, groups = fixed_occurrences(names[trials], train, test, REPETITIONS)
    return trials[early], trials[groups], test


def pre_response_input(data, rows, channels, times):
    ends = np.arange(-796, 1249, 4)
    idx = np.searchsorted(times, ends)
    if not np.array_equal(times[idx], ends) or not np.array_equal(times[idx - 1], ends - 2):
        raise ValueError("Expected a complete pre-response grid at 500 Hz")
    wave = data[np.ix_(rows, channels, idx)].astype(float)
    wave += data[np.ix_(rows, channels, idx - 1)]
    return dict(times=ends, data=wave * .5)


def ocular_directions(features, ntrain, bins):
    return np.column_stack([ridge_scores(fit_ridge(features[:ntrain], (bins == k).astype(int)), features[ntrain:])
                            for k in range(8)])


def montage(eeg, names, person):
    labels, times = target_grid(eeg, len(names), person)
    nscalp = int(eeg["nScalpChans"])
    scalp = labels[:nscalp]
    dropped = set(np.atleast_1d(eeg["droppedElectrodes"]).tolist())
    if set(scalp) != SCALP - dropped or not dropped <= SCALP or set(scalp) & dropped:
        raise ValueError("Unexpected active scalp montage")
    eyes = [labels.index(k) for k in ("HEOG", "VEOG")]
    return times, [*range(nscalp), *eyes], nscalp


def calibration(early, angles, artifacts):
    angles = np.asarray(angles[early], dtype=float)
    keep = (artifacts[early] == 0) & (side(angles) >= 0)
    return early[keep], np.floor(angles[keep] % 360 / 45).astype(int)


def model_vectors(power, volts, nscalp, bins):
    n = len(bins)
    head = direction_channels(power[:n, :nscalp], bins, power[n:, :nscalp])
    if not (power[:, nscalp:] > 0).all():
        raise ValueError("Invalid EOG power")
    eye = ocular_directions(np.column_stack([np.log(power[:, nscalp:]), volts]), n, bins)
    vectors = np.column_stack([head, eye])
    if not np.isfinite(vectors).all():
        raise ValueError("Non-finite direction scores")
    return vectors


def original_vectors(data, rows, channels, times, nscalp, bins):
    r = pre_response_input(data, rows, channels, times)
    power = total_power(r, np.arange(len(rows)), list(range(nscalp + 2)), pre_response=True)
    eog = r["data"][:, nscalp:]
    baseline = (r["times"] >= -200) & (r["times"] < 0)
    volts = eog[:, :, r["times"] >= 588].mean(axis=-1) - eog[:, :, baseline].mean(axis=-1)
    return model_vectors(power, volts, nscalp, bins)


def predict_person(args):
    person, cache, spec, fetch, source = args
    beh, eeg = target_files(cache, person, spec, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    times, channels, nscalp = montage(eeg, names, person)
    early, groups, _ = occurrences(names, beh["cond"], source)
    train, bins = calibration(early, beh["presented"], eeg["artifactIndCleaned"])
    if len(np.unique(bins)) != 8:
        return []
    rows = np.r_[train, groups.ravel()]
    vectors = original_vectors(eeg["data"], rows, channels, times, nscalp, bins)
    return [(person, names[idx], rep, idx, *v) for idx, rep, v in
            zip(groups.ravel(), np.tile(REPETITIONS, len(groups)), vectors)]


def scored_person(args, ledger):
    person, cache, spec, fetch, source = args
    r = read_target(cache, person, spec, fetch, source)
    _, candidates, catalog = occurrences(r["names"], r["condition"], source)
    recall = np.flatnonzero(r["condition"] == 2)
    retr = {k: r[k][recall] for k in ("names", "angles", "clicks", "artifact")}
    train_items = sorted(set(retr["names"]).intersection(source["train_items"]))
    train, selected, audit = held_trial_groups(retr, train_items, catalog, REPETITIONS)
    bins = np.floor(retr["angles"][train] % 360 / 45).astype(int)
    if np.unique(bins).size != 8:
        if ledger:
            raise ValueError("Predictions exist for an ineligible participant")
        return audit, catalog, None
    check_frozen_trials(person, ledger, r["names"], candidates)
    groups = recall[selected]
    if not len(groups):
        return audit, catalog, None
    angles = r["angles"][groups]
    if not ((angles % 360) == (angles[:, :1] % 360)).all():
        raise ValueError("Angles disagree across the three repetitions")
    avg = np.stack([np.mean([ledger[idx][2] for idx in rows], axis=0) for rows in groups])
    return audit, catalog, dict(subject=np.full(len(groups), person), item=r["names"][groups[:, 0]],
                                bin=np.floor(angles[:, 0] % 360 / 45).astype(int), side=side(angles[:, 0]),
                                click=(side(r["clicks"][groups]).sum(axis=1) >= 2).astype(int),
                                scalp=avg[:, :8], ocular=avg[:, 8:])


def score(cache, path, expected_sha, fetch):
    ledger = read_ledger(path, expected_sha, FIELDS)
    args = inputs(cache, fetch)
    if set(ledger) - {a[0] for a in args}:
        raise ValueError("Unknown participant in the ledger")
    audits, tables, excluded = {}, [], []
    catalog = None
    for a in args:
        audit, items, table = scored_person(a, ledger.get(a[0], {}))
        if catalog is not None and items != catalog:
            raise ValueError("Different held-out catalogs")
        catalog = items
        audits[a[0]] = audit
        if table is None:
            excluded.append(a[0])
        else:
            tables.append(table)
    if not tables:
        raise ValueError("No eligible complete groups")
    data = {k: np.concatenate([table[k] for table in tables]) for k in tables[0]}
    subjects, items, y = data["subject"], data["item"], data["side"]
    indices = np.array([catalog.index(item) for item in items])
    tuning, sides, draws = {}, {}, {}
    for mode in MODES:
        tuning[mode], draws[mode] = tuning_with_draws(data[mode], data["bin"], subjects, indices, len(catalog))
        sides[mode] = side_metrics(data[mode], y, subjects, items, catalog)
    sides["click_majority"] = dict(balanced_accuracy=measure(y, data["click"], subjects)["macro_balanced_accuracy"],
                                   interval=crossed_interval(y, data["click"], subjects, items,
                                                             dict.fromkeys(catalog, "ring"), catalog))
    difference = tuning["scalp"]["adjusted_slope"] - tuning["ocular"]["adjusted_slope"]
    interval = np.quantile(draws["scalp"] - draws["ocular"], [.025, .975]).tolist()
    counts = {phase: {k: sum(a[phase][k] for a in audits.values()) for k in next(iter(audits.values()))[phase]}
              for phase in ("train", "test")}
    return dict(dataset="Sutterer et al. 2019 experiment 2, same-day retrieval", ledger_sha256=expected_sha,
                frozen_trials=sum(map(len, ledger.values())), people=len(tables), excluded_people=excluded,
                items=len(set(items)), groups=len(y), counts=counts, participant_audits=audits,
                repetitions=list(REPETITIONS), tuning=tuning, sides=sides,
                scalp_minus_ocular=dict(adjusted_slope_difference=difference, paired_interval_95=interval,
                                        scalp_advantage=bool(interval[0] > 0)))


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
    evaluate.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "predict":
        print(write_predictions(inputs(args.cache, args.fetch), predict_person, FIELDS, args.ledger, args.jobs))
    else:
        if args.output.resolve() == args.ledger.resolve():
            parser.error("Choose separate prediction and result files")
        report = score(args.cache, args.ledger, args.sha256, args.fetch)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
