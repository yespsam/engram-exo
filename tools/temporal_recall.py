"""Learn recall-specific temporal voltage weights and evaluate frozen models across people and items."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from tools import early_recall
from tools.late_voltage import balanced_draws
from tools.recognition import apply_ridge
from tools.spatial_encoding import voltage_bins
from tools.spatial_recall import measure

FROZEN = Path(__file__).with_name("temporal-recall-model.json")
STARTS = tuple(range(100, 1200, 100))
SIGNALS = ("temporal_scalp", "mean_scalp", "temporal_ocular", "early_scalp")
DRAWS = 10000


def features(record, trials):
    scalp, eye = voltage_bins(record, trials, STARTS)
    mean = scalp.reshape(len(trials), len(STARTS), 4).mean(axis=1)
    return dict(temporal_scalp=scalp, mean_scalp=mean, temporal_ocular=eye, early_scalp=scalp[:, :12])


def fit(cache, fetch=False):
    bundle = early_recall.fit(cache, fetch, features=features, signals=SIGNALS)
    previous = json.loads(early_recall.FROZEN.read_text())
    for key in ("train_people", "same_day_test_people", "pictures", "train_class_counts"):
        if bundle[key] != previous[key]:
            raise ValueError(f"Early recall reference differs for {key}")
    for name, values in previous["models"]["early_scalp"].items():
        np.testing.assert_allclose(bundle["models"]["early_scalp"][name], values, rtol=1e-10, atol=1e-12)
    return dict(bundle, bin_starts_ms=list(STARTS), bin_width_ms=100, baseline_ms=[-200, 0])


def summarize(table, items, predictions):
    y, ids = table["target"], table["subject"]
    order = (*SIGNALS, "click")
    pred = np.column_stack([predictions[k] for k in order])
    draws = balanced_draws(y, pred, ids, table["item"], items, DRAWS)
    points, scores, contrasts = {}, {}, {}
    for j, name in enumerate(order):
        m = measure(y, pred[:, j], ids)
        points[name] = m["macro_balanced_accuracy"]
        scores[name] = dict(accuracy=points[name], interval_95=np.quantile(draws[:, j], [.025, .975]).tolist(),
                            confusion=m["pooled_confusion"])
    for j, control in enumerate(SIGNALS[1:], 1):
        delta = draws[:, 0] - draws[:, j]
        contrasts[control] = dict(estimate=points["temporal_scalp"] - points[control],
                                  interval_95=np.quantile(delta, [.025, .975]).tolist())
    wrong = y != table["click"]
    lo = scores["temporal_scalp"]["interval_95"][0]
    beats_eye = contrasts["temporal_ocular"]["interval_95"][0] > 0
    beats_mean = contrasts["mean_scalp"]["interval_95"][0] > 0
    return dict(trials=len(y), participants=len(np.unique(ids)), test_per_side=np.bincount(y, minlength=2).tolist(),
                usable_draws=len(draws), scores=scores, temporal_minus=contrasts,
                wrong_clicks=int(wrong.sum()), follows_true_on_error=int((pred[wrong, 0] == y[wrong]).sum()),
                follows_click_on_error=int((pred[wrong, 0] == table["click"][wrong]).sum()),
                meets_temporal_criteria=bool(lo > .5 and beats_mean and beats_eye),
                meets_prototype_accuracy_and_eye=bool(points["temporal_scalp"] >= .70 and lo >= .60 and beats_eye))


def score(same_cache, next_cache, fetch=False):
    payload = FROZEN.read_bytes()
    frozen = json.loads(payload)
    if frozen["bin_starts_ms"] != list(STARTS) or frozen["bin_width_ms"] != 100 or frozen["baseline_ms"] != [-200, 0]:
        raise ValueError("Unexpected time windows in frozen model")
    cohorts, rows = {}, []
    for batch, items, table, audit in early_recall.evaluation_cohorts(same_cache, next_cache, frozen, fetch, features):
        predictions = {k: apply_ridge(frozen["models"][k], table[k]) for k in SIGNALS}
        predictions["click"] = table["click"]
        cohorts[batch] = dict(summarize(table, items, predictions), screening=audit)
        trial_cols = [table[k] for k in ("subject", "item", "source_index", "target", "click")]
        rows.extend((batch, *row) for row in zip(*trial_cols, *(predictions[k] for k in SIGNALS)))
    report = dict(model_sha256=hashlib.sha256(payload).hexdigest(), repetition=5, bootstrap_draws=DRAWS,
                  seed=519, cohorts=cohorts, replicated_temporal_advantage=all(
                      b["meets_temporal_criteria"] for b in cohorts.values()),
                  both_meet_prototype_accuracy_and_eye=all(b["meets_prototype_accuracy_and_eye"] for b in cohorts.values()))
    return report, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    trainer = sub.add_parser("fit")
    trainer.add_argument("same_cache", type=Path)
    scorer = sub.add_parser("score")
    scorer.add_argument("same_cache", type=Path)
    scorer.add_argument("next_cache", type=Path)
    scorer.add_argument("--predictions", type=Path)
    for cmd in (trainer, scorer):
        cmd.add_argument("output", type=Path)
        cmd.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    paths = [p.resolve() for p in (FROZEN, args.output, getattr(args, "predictions", None)) if p is not None]
    if len(paths) != len(set(paths)):
        parser.error("Choose output paths distinct from each other and the published model")
    if args.command == "fit":
        early_recall.write_json(args.output, fit(args.same_cache, args.fetch))
    else:
        report, trials = score(args.same_cache, args.next_cache, args.fetch)
        early_recall.write_json(args.output, report)
        if args.predictions:
            with args.predictions.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.writer(stream)
                writer.writerow(["batch", "subject", "object", "source_index_zero_based", "true_side", "clicked_side", *SIGNALS])
                writer.writerows(trials)
