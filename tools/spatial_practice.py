"""Compare paired first and eighth recalls using the frozen experiment 1 models."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools.recognition_objects import crossed_interval
from tools.spatial_recall import measure, side
from tools.spatial_transfer import (
    MODELS, SOURCE_RESULT, TARGET_LOCK, frozen_predictions, read_target, target_features, training_data,
)


def select_pairs(names, condition, angles, clicks, artifact, held):
    retrieval = np.flatnonzero(condition == 2)
    rows = []
    for item in held:
        occurrences = retrieval[names[retrieval] == item]
        if len(occurrences) >= 8:
            rows.append((occurrences[0], occurrences[7]))
    trials = np.asarray(rows, dtype=int).reshape(-1, 2)
    clean = trials[(artifact[trials] == 0).all(axis=1)]
    known = clean[(side(angles[clean]) >= 0).all(axis=1)]
    keep = known[(side(clicks[known]) >= 0).all(axis=1)]
    counts = dict(candidates=len(held), missing_repetitions=len(held) - len(trials),
                  artifact_either=len(trials) - len(clean), true_side_unknown=len(clean) - len(known),
                  click_side_unknown=len(known) - len(keep), included=len(keep))
    return keep, counts


def paired_session(cache, person, specs, fetch, source):
    r = read_target(cache, person, specs, fetch, source)
    trials, counts = select_pairs(r["names"], r["condition"], r["angles"], r["clicks"], r["artifact"], r["held"])
    return dict(names=r["names"][trials[:, 0]], target=side(r["angles"][trials[:, 0]]),
                clicks=side(r["clicks"][trials]), indices=trials, counts=counts, held=r["held"],
                features=target_features(r, trials.ravel()))


def paired_scores(y, outputs, people, items, catalog):
    scores = {}
    for label, predictions in outputs.items():
        early, late = predictions.T
        first = measure(y, early, people)
        eighth = measure(y, late, people)
        strata = dict.fromkeys(catalog, "ring")
        ci = crossed_interval(y, late, people, items, strata, catalog, baseline_predictions=early)
        change = eighth["macro_balanced_accuracy"] - first["macro_balanced_accuracy"]
        scores[label] = dict(first=first["macro_balanced_accuracy"], eighth=eighth["macro_balanced_accuracy"],
                             paired_change=change, paired_interval=ci,
                             first_confusion=first["pooled_confusion"], eighth_confusion=eighth["pooled_confusion"])
        if label == "posterior_alpha":
            scores[label]["eighth_interval"] = crossed_interval(y, late, people, items, strata, catalog)
    return scores


def behavior_transitions(y, clicks, scalp):
    correct_click = clicks == y[:, None]
    groups = {}
    for label, pattern in (("both_wrong", (False, False)), ("wrong_to_correct", (False, True)),
                           ("correct_to_wrong", (True, False)), ("both_correct", (True, True))):
        mask = (correct_click == pattern).all(axis=1)
        hits = (scalp[mask] == y[mask, None]).sum(axis=0)
        groups[label] = dict(pairs=int(mask.sum()), first_scalp_correct=int(hits[0]), eighth_scalp_correct=int(hits[1]))
    return groups


def run(source_cache, target_cache, fetch=False):
    source = json.loads(SOURCE_RESULT.read_text())
    train_y, train_x = training_data(source_cache, source, fetch)
    specs = json.loads(TARGET_LOCK.read_text())
    subjects = sorted(map(int, specs))
    if len(subjects) != 24:
        raise ValueError("Expected the 24 participants from the transfer experiment")
    target_cache.mkdir(parents=True, exist_ok=True)
    sessions = [paired_session(target_cache, p, specs[str(p)], fetch, source) for p in subjects]
    catalog = sessions[0]["held"]
    if any(s["held"] != catalog for s in sessions):
        raise ValueError("Participant held-out catalogs differ")
    ids = np.concatenate([np.full(len(s["target"]), p) for p, s in zip(subjects, sessions)])
    y, names, clicks, indices = (np.concatenate([s[k] for s in sessions]) for k in ("target", "names", "clicks", "indices"))
    x = {k: np.vstack([s["features"][k] for s in sessions]) for k in train_x}
    predictions = frozen_predictions(train_x, train_y, x)
    outputs = dict(click=clicks, **{k: v.reshape(len(y), 2) for k, v in predictions.items()})
    scores = paired_scores(y, outputs, ids, names, catalog)
    audit = {p: s["counts"] for p, s in zip(subjects, sessions)}
    totals = {k: sum(a[k] for a in audit.values()) for k in sessions[0]["counts"]}
    report = dict(training="Sutterer et al. 2019 experiment 1", evaluation="Experiment 2, retrievals 1 and 8",
                  train_trials=len(train_y), held_items=catalog, pair_counts=totals, participants=audit,
                  class_order=source["class_order"], included_per_side=np.bincount(y, minlength=2).tolist(),
                  scores=scores, behavior_transitions=behavior_transitions(y, clicks, outputs["posterior_alpha"]),
                  both_improved=all(scores[k]["paired_interval"]["percentile_95"][0] > 0 for k in ("click", "posterior_alpha")))
    rows = zip(ids, names, y, *indices.T, *clicks.T, *(col for k in MODELS for col in outputs[k].T))
    return report, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_cache", type=Path)
    parser.add_argument("target_cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing or damaged public MAT files")
    parser.add_argument("--predictions", type=Path, help="export one row per retained participant/item pair")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Choose different summary and prediction paths")
    result, records = run(args.source_cache, args.target_cache, args.fetch)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["subject", "object", "true_side", "first_index", "eighth_index", "first_click", "eighth_click",
                             *(stage + "_" + k for k in MODELS for stage in ("first", "eighth"))])
            writer.writerows(records)
