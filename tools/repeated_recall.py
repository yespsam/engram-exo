"""Test matched one-, two- and three-recall predictions for the same held-out object."""
import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from tools.early_recall import permutation_test
from tools.recognition_objects import crossed_interval
from tools.spatial_iem import SCALP, held_trial_groups, trial_scores
from tools.spatial_recall import LOCK, item_split, measure, read_day_two, side, source_file


def cumulative_predictions(margins):
    """Combine continuous direction evidence in occurrence order. A zero mean is right."""
    if margins.ndim != 2 or margins.shape[1] != 3 or not np.isfinite(margins).all():
        raise ValueError("Expected three finite direction scores per object")
    means = np.cumsum(margins, axis=1) / np.arange(1, 4)
    return (means >= 0).astype(int)


def person_result(args):
    cache, person, spec, fetch, train_items, test_items = args
    record = read_day_two(source_file(cache, person, spec, fetch))
    labels = list(record["labels"])
    if (set(labels[:20]) != set(SCALP) or item_split(record["names"]) != (train_items, test_items)
            or not np.array_equal(record["position_bins"], np.floor(record["angles"] % 360 / 45).astype(int))):
        raise ValueError("Unexpected montage, object partition, or direction bins")
    train, groups, audit = held_trial_groups(record, train_items, test_items, [5, 6, 7])
    target = side(record["angles"][groups])
    if len(np.unique(target[:, 0])) != 2 or not (target == target[:, :1]).all():
        raise ValueError("Incomplete or inconsistent objective sides for this participant")
    scalp, eye = trial_scores(record, list(range(20)), [labels.index("HEOG"), labels.index("VEOG")],
                              train, groups.ravel())
    return (person, audit, dict(indices=groups, names=record["names"][groups[:, 0]], target=target[:, 0],
                                click=side(record["clicks"][groups]), scalp=scalp.reshape(groups.shape),
                                ocular=eye.reshape(groups.shape)))


def run(cache, *, fetch=False, jobs=1):
    specs = json.loads(LOCK.read_text())
    source = json.loads((LOCK.parents[1] / "docs" / "spatial-recall-result.json").read_text())
    people = sorted(map(int, specs))
    if jobs < 1 or len(people) != 27:
        raise ValueError("Expected 27 participants and at least one worker")
    cache.mkdir(parents=True, exist_ok=True)
    train, test = source["train_items"], source["test_items"]
    args = [(cache, p, specs[str(p)], fetch, train, test) for p in people]
    if jobs == 1:
        results = [person_result(a) for a in args]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(person_result, args))

    ids = np.concatenate([np.full(len(t["target"]), p) for p, _, t in results])
    data = {k: np.concatenate([t[k] for _, _, t in results]) for k in results[0][2]}
    y, items = data["target"], data["names"]
    strata = dict.fromkeys(test, "ring")
    by_mode = {}
    for model in ("scalp", "ocular"):
        for stage, pred in enumerate(cumulative_predictions(data[model]).T, 1):
            by_mode[f"{model}_{stage}"] = pred
    by_mode["scalp_seventh_only"] = (data["scalp"][:, 2] >= 0).astype(int)
    by_mode["click_majority"] = (data["click"].sum(axis=1) >= 2).astype(int)
    scores = {}
    for k, pred in by_mode.items():
        m = measure(y, pred, ids)
        scores[k] = dict(accuracy=m["macro_balanced_accuracy"], confusion=m["pooled_confusion"],
                         interval=crossed_interval(y, pred, ids, items, strata, test))
    contrasts = {}
    for label, baseline in (("three_minus_one", "scalp_1"), ("three_minus_seventh", "scalp_seventh_only"),
                            ("three_minus_eye", "ocular_3")):
        new, old = by_mode["scalp_3"] == y, by_mode[baseline] == y
        contrasts[label] = dict(gain=scores["scalp_3"]["accuracy"] - scores[baseline]["accuracy"],
                                corrected=int((new & ~old).sum()), lost=int((~new & old).sum()),
                                interval=crossed_interval(y, by_mode["scalp_3"], ids, items, strata, test,
                                                          baseline_predictions=by_mode[baseline]))
    audits = {p: a for p, a, _ in results}
    totals = {phase: {k: sum(a[phase][k] for a in audits.values()) for k in results[0][1][phase]}
              for phase in ("train", "test")}
    report = dict(dataset="Sutterer et al. 2019 experiment 1 day 2", repetitions=[5, 6, 7], class_order=["left", "right"],
                  counts=totals, participant_audits=audits, test_counts=np.bincount(y, minlength=2).tolist(),
                  unique_test_items=len(set(items)), scores=scores, paired_contrasts=contrasts,
                  single_click_accuracies=[measure(y, p, ids)["macro_balanced_accuracy"] for p in data["click"].T],
                  permutation_three=permutation_test(y, by_mode["scalp_3"], ids),
                  improvement_supported=bool(contrasts["three_minus_one"]["interval"]["percentile_95"][0] > 0),
                  at_numeric_target=bool(scores["scalp_3"]["accuracy"] >= .70 and
                                         scores["scalp_3"]["interval"]["percentile_95"][0] >= .60))
    rows = zip(ids, items, y, *data["indices"].T, *data["click"].T, *data["scalp"].T, *data["ocular"].T,
               *(by_mode[k] for k in by_mode))
    return report, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--fetch", action="store_true", help="fetch missing or damaged experiment 1 MAT files")
    parser.add_argument("--predictions", type=Path, help="write one row per complete participant/item group")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Choose distinct output files")
    report, rows = run(args.cache, fetch=args.fetch, jobs=args.jobs)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["subject", "object", "true_side",
                             *(f"{label}_{r}" for label in ("source_index", "click", "scalp_margin", "ocular_margin")
                               for r in (5, 6, 7)), *report["scores"]])
            writer.writerows(rows)
