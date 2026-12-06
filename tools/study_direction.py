"""Compare eight-direction scalp and ocular scores in paired study and retrieval trials."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.direction_replication import calibration, inputs, model_vectors, montage, occurrences, original_vectors
from tools.direction_metrics import tuning_with_draws
from tools.held_direction import HEADER, REPETITIONS, check_frozen_trials, read_ledger, write_predictions
from tools.recognition_objects import crossed_interval
from tools.spatial_iem import RIGHT, held_trial_groups
from tools.spatial_recall import measure, side
from tools.spatial_transfer import paired_window, read_target, target_files

CONDITIONS = {"study": 1, "recall": 2}
WINDOWS = ("early", "late", "original")
MODES = ("scalp", "ocular")
FIELDS = HEADER[:4] + [f"{w}_{m}_{k}" for w in WINDOWS for m in MODES for k in range(8)]


def isolated_features(data, rows, channels, times, start, baseline):
    wave = paired_window(data, rows, channels, times, start, start + 500)
    volts = wave[:, -2:].mean(axis=-1) - baseline
    centered = wave - wave.mean(axis=-1, keepdims=True)
    hann = np.hanning(126)[:-1]
    spectrum = np.fft.rfft(centered * hann, axis=-1)
    # A 500 ms segment has a 2 Hz Fourier spacing.
    power = (np.abs(spectrum[:, :, 4:7]) ** 2).sum(axis=-1)
    return power, volts


def candidate_splits(names, condition, source):
    splits = {key: occurrences(names, condition, source, code) for key, code in CONDITIONS.items()}
    if max(v[0].max() for v in splits.values()) >= min(v[1].min() for v in splits.values()):
        raise ValueError("Cross-condition overlap between calibration and testing")
    if splits["study"][2] != splits["recall"][2]:
        raise ValueError("Study and retrieval use different held-out objects")
    return splits


def predict_person(args):
    person, cache, specs, fetch, source = args
    beh, eeg = target_files(cache, person, specs, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    times, channels, nscalp = montage(eeg, names, person)
    splits = candidate_splits(names, beh["cond"], source)
    output = []
    for early, groups, _ in splits.values():
        train, bins = calibration(early, beh["presented"], eeg["artifactIndCleaned"])
        if len(set(bins)) != 8:
            return []
        rows = np.r_[train, groups.ravel()]
        data = eeg["data"]
        baseline = paired_window(data, rows, channels[-2:], times, -200, 0).mean(axis=-1)
        vectors = []
        for start in (0, 750):
            power, volts = isolated_features(data, rows, channels, times, start, baseline)
            vectors.append(model_vectors(power, volts, nscalp, bins))
        vectors.append(original_vectors(data, rows, channels, times, nscalp, bins))
        for idx, rep, vec in zip(groups.ravel(), np.tile(REPETITIONS, len(groups)), np.column_stack(vectors)):
            output.append((person, names[idx], rep, idx, *vec))
    return output


def paired_groups(record, splits):
    kept, audit = {}, {}
    for key, condition in CONDITIONS.items():
        _, _, catalog = splits[key]
        ids = np.flatnonzero(record["condition"] == condition)
        part = {k: record[k][ids] for k in ("names", "angles", "clicks", "artifact")}
        training = sorted(set(part["names"]) - set(catalog))
        _, groups, audit[key] = held_trial_groups(part, training, catalog, REPETITIONS)
        kept[key] = {record["names"][g[0]]: g for g in ids[groups]}
    common = sorted(kept["study"].keys() & kept["recall"].keys())
    rows = {k: np.asarray([kept[k][i] for i in common], dtype=int).reshape(-1, 3) for k in CONDITIONS}
    return common, rows, audit


def scored_person(args, ledger):
    person, cache, specs, fetch, source = args
    record = read_target(cache, person, specs, fetch, source)
    splits = candidate_splits(record["names"], record["condition"], source)
    common, rows, audit = paired_groups(record, splits)
    catalog = splits["study"][2]
    if any(len(set(calibration(early, record["angles"], record["artifact"])[1])) != 8
           for early, _, _ in splits.values()):
        if ledger:
            raise ValueError("Unexpected predictions for an ineligible participant")
        return audit, catalog, None
    candidates = np.concatenate([g for _, g, _ in splits.values()])
    check_frozen_trials(person, ledger, record["names"], candidates)
    if not common:
        return audit, catalog, None
    angles = record["angles"][rows["study"][:, 0]] % 360
    table = dict(item=np.array(common), subject=np.full(len(common), person), bin=(angles // 45).astype(int),
                 side=side(angles))
    for key, groups in rows.items():
        if not (record["angles"][groups] % 360 == angles[:, None]).all():
            raise ValueError("Study and recall location labels disagree")
        table[key] = np.stack([np.mean([ledger[idx][2] for idx in group], axis=0) for group in groups])
        table[key + "_click"] = (side(record["clicks"][groups]).sum(axis=1) >= 2).astype(int)
    return audit, catalog, table


def evaluate(table, catalog):
    ids, items, bins, y = (table[k] for k in ("subject", "item", "bin", "side"))
    col = {item: i for i, item in enumerate(catalog)}
    indices = np.array([col[i] for i in items])
    strata = dict.fromkeys(catalog, "ring")

    def accuracy(pred):
        return dict(balanced_accuracy=measure(y, pred, ids)["macro_balanced_accuracy"],
                    interval_95=crossed_interval(y, pred, ids, items, strata, catalog)["percentile_95"])

    profiles, boots, clicks = {}, {}, {}
    for condition in CONDITIONS:
        clicks[condition] = accuracy(table[condition + "_click"])
        vectors = table[condition].reshape(len(y), len(WINDOWS), len(MODES), 8)
        for w, window in enumerate(WINDOWS):
            for m, mode in enumerate(MODES):
                key = f"{condition}_{window}_{mode}"
                value = vectors[:, w, m]
                profile, boots[key] = tuning_with_draws(value, bins, ids, indices, len(catalog))
                profile["peak_side"] = accuracy(np.isin(value.argmax(axis=1), RIGHT).astype(int))
                profiles[key] = profile

    def contrast(new, old):
        return dict(first=new, second=old, difference=profiles[new]["adjusted_slope"] - profiles[old]["adjusted_slope"],
                    paired_interval_95=np.quantile(boots[new] - boots[old], [.025, .975]).tolist())

    eye = contrast("study_early_scalp", "study_early_ocular")
    comparisons = []
    for m in MODES:
        for w in WINDOWS:
            comparisons.append(contrast(f"study_{w}_{m}", f"recall_{w}_{m}"))
        comparisons.append(contrast(f"study_early_{m}", f"study_late_{m}"))
    return dict(profiles=profiles, paired_comparisons=comparisons, click_majority=clicks,
                visible_peak_supported=profiles["study_early_scalp"]["direction_peak_supported"],
                visible_scalp_minus_eye=eye, visible_scalp_advantage=bool(eye["paired_interval_95"][0] > 0))


def paired_cohort(cache, ledger, expected_sha, fetch):
    """Join frozen trial scores to the common complete study and recall groups."""
    args = inputs(cache, fetch)
    if set(ledger) - {a[0] for a in args}:
        raise ValueError("Unknown participant in predictions")
    audits, tables, excluded = {}, [], []
    catalog = None
    for arg in args:
        audit, items, table = scored_person(arg, ledger.get(arg[0], {}))
        if catalog is not None and catalog != items:
            raise ValueError("Held-out catalogs differ")
        catalog = items
        audits[arg[0]] = dict(audit, paired=0 if table is None else len(table["item"]))
        if table is None:
            excluded.append(arg[0])
        else:
            tables.append(table)
    if not tables:
        raise ValueError("No valid matched groups")
    data = {k: np.concatenate([t[k] for t in tables]) for k in tables[0]}
    first = next(iter(audits.values()))
    counts = {cond: {phase: {k: sum(a[cond][phase][k] for a in audits.values()) for k in first[cond][phase]}
                     for phase in ("train", "test")} for cond in CONDITIONS}
    metadata = dict(dataset="Sutterer et al. 2019 experiment 2", ledger_sha256=expected_sha,
                frozen_trials=sum(map(len, ledger.values())), groups=len(data["side"]), people=len(tables),
                target_counts=np.bincount(data["side"], minlength=2).tolist(),
                people_with_both_sides=sum(len(set(t["side"])) == 2 for t in tables),
                items=len(set(data["item"])), excluded_people=excluded, counts=counts, participant_audits=audits)
    return metadata, data, catalog


def score(cache, path, expected_sha, fetch):
    ledger = read_ledger(path, expected_sha, FIELDS)
    metadata, data, catalog = paired_cohort(cache, ledger, expected_sha, fetch)
    return dict(metadata, **evaluate(data, catalog))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    predict = commands.add_parser("predict")
    evaluate_cmd = commands.add_parser("score")
    for command in (predict, evaluate_cmd):
        command.add_argument("cache", type=Path)
        command.add_argument("ledger", type=Path)
        command.add_argument("--fetch", action="store_true")
    predict.add_argument("--jobs", type=int, default=1)
    evaluate_cmd.add_argument("output", type=Path)
    evaluate_cmd.add_argument("--sha256", required=True)
    args = parser.parse_args()
    if args.command == "predict":
        print(write_predictions(inputs(args.cache, args.fetch), predict_person, FIELDS, args.ledger, args.jobs))
    else:
        if args.output.resolve() == args.ledger.resolve():
            parser.error("Choose separate prediction and result files")
        report = score(args.cache, args.ledger, args.sha256, args.fetch)
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
