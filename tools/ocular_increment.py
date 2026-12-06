"""Measure paired predictive gain from adding four scalp leads to Fp2."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools.recognition import individual, participant_signals, predict
from tools.recognition_objects import crossed_interval, split, target_catalog


def changes(y, baseline, combined):
    old, new = baseline == y, combined == y
    return dict(both_correct=int((old & new).sum()), both_wrong=int((~old & ~new).sum()),
                corrected=int((~old & new).sum()), lost=int((old & ~new).sum()))


def paired_scores(y, baseline, combined, ids, objects, catalog, held_items):
    base_table = individual(y, baseline, ids)
    combined_table = individual(y, combined, ids)
    subjects = []
    base_recalls, combined_recalls, deltas = [], [], []
    for before, after in zip(base_table, combined_table):
        score = before["balanced_accuracy"]
        delta = None
        if score is not None:
            delta = after["balanced_accuracy"] - score
            base_recalls.append(before["recall"])
            combined_recalls.append(after["recall"])
            deltas.append(delta)
        subjects.append(dict(subject=before["subject"], baseline_matrix=before["matrix"],
                             combined_matrix=after["matrix"], delta=delta))
    if not deltas:
        raise ValueError("No test participant had both answers")
    by_person = np.random.default_rng(519).choice(deltas, (10000, len(deltas))).mean(axis=1)
    per_class = {}
    for cls, name in enumerate(("Know", "Remember")):
        mask = y == cls
        per_class[name] = changes(y[mask], baseline[mask], combined[mask])
    return dict(baseline_balanced_accuracy=float(np.mean(base_recalls)),
                combined_balanced_accuracy=float(np.mean(combined_recalls)),
                baseline_macro_recall=np.mean(base_recalls, axis=0).tolist(),
                combined_macro_recall=np.mean(combined_recalls, axis=0).tolist(),
                delta=float(np.mean(deltas)), participant_paired_95=np.quantile(by_person, [.025, .975]).tolist(),
                crossed_paired=crossed_interval(y, combined, ids, objects, catalog, held_items,
                                                baseline_predictions=baseline),
                transitions=changes(y, baseline, combined), transitions_by_class=per_class, subjects=subjects)


def run(snapshot, cache):
    catalog = None
    ids, objects, labels = [], [], []
    ocular_rows, scalp_rows = [], []
    for sub, trials, scalp, ocular, _, _ in participant_signals(snapshot, cache):
        current = target_catalog(trials)
        if catalog is not None and current != catalog:
            raise ValueError("Participants have different object catalogs")
        catalog = current
        for i, (_, row) in enumerate(trials):
            if row["rk_judg"] in ("Know", "Remember"):
                ids.append(int(sub[4:]))
                objects.append(row["obj"])
                labels.append(int(row["rk_judg"] == "Remember"))
                ocular_rows.append(ocular[i])
                scalp_rows.append(scalp[i])
    ids, objects, y = np.array(ids), np.array(objects), np.array(labels)
    train, test, manifest = split(ids, objects, catalog)
    eye = np.asarray(ocular_rows)
    both = np.column_stack([eye, scalp_rows])
    baseline = predict(eye[train], y[train], eye[test])
    combined = predict(both[train], y[train], both[test])
    held_items = [item for group in manifest["catalog"].values() for item in group["test"]]
    result = paired_scores(y[test], baseline, combined, ids[test], objects[test], catalog, held_items)
    report = dict(dataset="ds005189 1.0.2", class_order=["Know", "Remember"], split=manifest,
                  train_counts=np.bincount(y[train], minlength=2).tolist(),
                  test_counts=np.bincount(y[test], minlength=2).tolist(), comparison=result)
    predictions = zip(ids[test], objects[test], y[test], baseline, combined)
    return report, predictions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--predictions", type=Path, help="write paired test predictions as CSV (0 Know, 1 Remember)")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Use different paths for the JSON report and CSV predictions")
    report, predictions = run(args.snapshot, args.cache)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["subject", "object", "reported", "fp2", "fp2_plus_scalp"])
            writer.writerows(predictions)
