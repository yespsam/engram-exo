"""Fit early recall models and score frozen parameters on two disjoint cohorts."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools.recognition import apply_ridge, fit_ridge
from tools.recognition_objects import crossed_interval
from tools.spatial_calibration import combine
from tools.spatial_encoding import early_features
from tools.spatial_recall import LOCK, measure, read_day_two, side, source_file
from tools.spatial_transfer import SOURCE_RESULT, TARGET_LOCK, read_target

FROZEN = Path(__file__).with_name("early-recall-model.json")
SIGNALS = ("early_scalp", "early_ocular")


def split_people(specs):
    people = sorted(map(int, specs))
    if len(people) != 24:
        raise ValueError("Expected 24 experiment 2 participants")
    held = people[2::3]
    return [p for p in people if p not in held], held


def recall_trials(record, catalog, repetitions, *, require_click, features=early_features):
    rows = np.arange(len(record["names"]))
    if "condition" in record:
        rows = rows[record["condition"] == 2]
    selected = []
    for item in catalog:
        occurrences = rows[record["names"][rows] == item]
        if len(occurrences) < max(repetitions):
            raise ValueError(f"Missing required recall of {item}")
        selected.extend(occurrences[r - 1] for r in repetitions)
    selected = np.sort(selected)
    clean = selected[record["artifact"][selected] == 0]
    target, clicks = side(record["angles"]), side(record["clicks"])
    known = clean[target[clean] >= 0]
    keep = known[clicks[known] >= 0] if require_click else known
    audit = dict(candidates=len(selected), artifact=len(selected) - len(clean), unknown_target=len(clean) - len(known),
                 unknown_click=len(known) - len(keep), included=len(keep))
    result = dict(source_index=keep, item=record["names"][keep], target=target[keep], click=clicks[keep],
                  **features(record, keep))
    return result, audit


def training_trials(cache, fetch, features):
    specs = json.loads(TARGET_LOCK.read_text())
    source = json.loads(SOURCE_RESULT.read_text())
    train_people, test_people = split_people(specs)
    cache.mkdir(parents=True, exist_ok=True)
    sessions, audit = [], {}
    all_items = set(source["train_items"]) | set(source["test_items"])
    splits = None
    for person in train_people:
        record = read_target(cache, person, specs[str(person)], fetch, source)
        present = set(record["names"])
        parts = dict(train=sorted(present.intersection(source["train_items"])), same_day=record["held"],
                     next_day=sorted(all_items - present))
        if [len(v) for v in parts.values()] != [39, 41, 40] or (splits is not None and parts != splits):
            raise ValueError("Unexpected stimulus catalog")
        splits = parts
        rows, audit[person] = recall_trials(record, splits["train"], range(1, 5), require_click=False, features=features)
        sessions.append(rows)
    train = combine(sessions)
    info = dict(train_people=train_people, same_day_test_people=test_people, pictures=splits, training_audit=audit,
                train_class_counts=np.bincount(train["target"], minlength=2).tolist(), threshold=0)
    return info, train


def fit(cache, fetch=False, *, features=early_features, signals=SIGNALS):
    info, train = training_trials(cache, fetch, features)
    models = {}
    for k in signals:
        model = fit_ridge(train[k], train["target"])
        models[k] = {name: arr.tolist() for name, arr in model.items()}
    return dict(info, models=models)


def permutation_test(y, pred, subjects, draws=2000):
    groups = [np.flatnonzero(subjects == p) for p in np.unique(subjects)]
    weights = np.zeros(len(y))
    for group in groups:
        for label in (0, 1):
            idx = group[y[group] == label]
            if not len(idx):
                raise ValueError("A participant lacks one target class")
            weights[idx] = 0.5 / (len(groups) * len(idx))
    observed = np.sum(weights * (pred == y))
    rng = np.random.default_rng(519)
    exceed = 0
    shuffled = np.empty_like(pred)
    for _ in range(draws):
        for group in groups:
            shuffled[group] = rng.permutation(pred[group])
        exceed += int(np.sum(weights * (shuffled == y)) >= observed - 1e-12)
    return dict(draws=draws, one_sided_p=(exceed + 1) / (draws + 1))


def score_cohort(table, catalog, models):
    y, ids, items = (table[k] for k in ("target", "subject", "item"))
    strata = dict.fromkeys(catalog, "ring")
    predictions = {k: apply_ridge(models[k], table[k]) for k in SIGNALS}
    predictions["click"] = table["click"]
    scores = {}
    for k, pred in predictions.items():
        m = measure(y, pred, ids)
        scores[k] = dict(accuracy=m["macro_balanced_accuracy"], confusion=m["pooled_confusion"],
                         interval=crossed_interval(y, pred, ids, items, strata, catalog))
    scalp, eye = (predictions[k] for k in SIGNALS)
    gain = scores["early_scalp"]["accuracy"] - scores["early_ocular"]["accuracy"]
    gain_ci = crossed_interval(y, scalp, ids, items, strata, catalog, baseline_predictions=eye)
    wrong = y != table["click"]
    numeric = scores["early_scalp"]["accuracy"] >= .70 and scores["early_scalp"]["interval"]["percentile_95"][0] >= .60
    report = dict(scores=scores, scalp_minus_ocular=gain, paired_interval=gain_ci,
                  permutation=permutation_test(y, scalp, ids), test_per_side=np.bincount(y, minlength=2).tolist(),
                  wrong_clicks=int(wrong.sum()), follows_true_on_error=int((scalp[wrong] == y[wrong]).sum()),
                  follows_click_on_error=int((scalp[wrong] == table["click"][wrong]).sum()),
                  meets_accuracy_and_interval=bool(numeric), beats_eye=bool(gain_ci["percentile_95"][0] > 0))
    rows = zip(ids, items, table["source_index"], y, table["click"], scalp, eye)
    return report, rows


def evaluation_cohorts(same_cache, next_cache, frozen, fetch, features):
    same_specs = json.loads(TARGET_LOCK.read_text())
    next_specs = json.loads(LOCK.read_text())
    source = json.loads(SOURCE_RESULT.read_text())
    train_people, same_people = split_people(same_specs)
    pictures = frozen["pictures"]
    same_items, next_items = pictures["same_day"], pictures["next_day"]
    if (frozen["train_people"] != train_people or frozen["same_day_test_people"] != same_people
            or len(set(pictures["train"]) | set(same_items) | set(next_items)) != 120
            or [len(pictures["train"]), len(same_items), len(next_items)] != [39, 41, 40]
            or len(next_specs) != 27 or frozen["threshold"] != 0):
        raise ValueError("Frozen split or threshold differs from the protocol")
    same_cache.mkdir(parents=True, exist_ok=True)
    next_cache.mkdir(parents=True, exist_ok=True)
    for batch, people, items in (("same_day", same_people, same_items),
                                  ("next_day", sorted(map(int, next_specs)), next_items)):
        sessions, audit = [], {}
        for person in people:
            if batch == "same_day":
                record = read_target(same_cache, person, same_specs[str(person)], fetch, source)
                if set(record["held"]) != set(items):
                    raise ValueError("Same-day evaluation catalog changed")
            else:
                record = read_day_two(source_file(next_cache, person, next_specs[str(person)], fetch))
            one, audit[person] = recall_trials(record, items, [5], require_click=True, features=features)
            one["subject"] = np.full(len(one["target"]), person)
            sessions.append(one)
        yield batch, items, combine(sessions), audit


def score(same_cache, next_cache, frozen, fetch=False):
    models = {k: {n: np.asarray(v, dtype=float) for n, v in frozen["models"][k].items()} for k in SIGNALS}
    reports, rows = {}, []
    for batch, items, table, audit in evaluation_cohorts(same_cache, next_cache, frozen, fetch, early_features):
        summary, trials = score_cohort(table, items, models)
        summary["participants"] = audit
        reports[batch] = summary
        rows.extend((batch, *row) for row in trials)
    return dict(test_repetition=5, cohorts=reports,
                both_meet_accuracy_interval_and_eye=all(r["meets_accuracy_and_interval"] and r["beats_eye"]
                                                      for r in reports.values())), rows


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    trainer = sub.add_parser("fit")
    trainer.add_argument("same_cache", type=Path)
    trainer.add_argument("output", type=Path)
    scorer = sub.add_parser("score")
    scorer.add_argument("same_cache", type=Path)
    scorer.add_argument("next_cache", type=Path)
    scorer.add_argument("output", type=Path)
    scorer.add_argument("--model", type=Path, default=FROZEN)
    scorer.add_argument("--predictions", type=Path)
    for command in (trainer, scorer):
        command.add_argument("--fetch", action="store_true", help="fetch missing or damaged pinned MAT files")
    args = parser.parse_args()
    if args.action == "fit":
        write_json(args.output, fit(args.same_cache, args.fetch))
    else:
        paths = [p.resolve() for p in (args.output, args.model, args.predictions) if p is not None]
        if len(paths) != len(set(paths)):
            parser.error("Use distinct model, report and prediction paths")
        result, trials = score(args.same_cache, args.next_cache, json.loads(args.model.read_text()), args.fetch)
        write_json(args.output, result)
        if args.predictions:
            with args.predictions.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["batch", "subject", "object", "source_index_zero_based", "true_side", "clicked_side", *SIGNALS])
                writer.writerows(trials)
