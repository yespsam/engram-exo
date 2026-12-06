"""Measure the sensitivity of the recall model to source-side synthetic voltage pulses."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools import early_recall, temporal_recall
from tools.late_voltage import balanced_draws
from tools.recognition import apply_ridge, fit_ridge
from tools.spatial_recall import measure

AMPLITUDES = tuple(i / 8 for i in range(17)) + (2.5, 3., 4., 6., 8.)
DRAWS = 100000
LOWER_TAIL = .05 / (2 * 2 * (len(AMPLITUDES) - 1))

# A unit peak pair difference is obtained by adding half the pulse to the left
# sensor and subtracting half from the right sensor. The baseline precedes it.
PROFILE = {500: .5, 600: 1., 700: .5}
TEMPLATE = np.repeat([PROFILE.get(t, 0.) for t in temporal_recall.STARTS], 4)


def inject(clean, pulse_sides, amplitude):
    if clean.shape != (len(pulse_sides), len(TEMPLATE)) or not np.isin(pulse_sides, (0, 1)).all():
        raise ValueError("Expected one binary pulse sign per 44-feature trial")
    return clean + (2 * np.asarray(pulse_sides, dtype=float) - 1)[:, None] * (amplitude * TEMPLATE)


def shuffled_sides(sides, people):
    rng = np.random.default_rng(610)
    shuffled = sides.copy()
    for person in np.unique(people):
        mask = people == person
        shuffled[mask] = rng.permutation(sides[mask])
    return shuffled


def cohort_predictions(table, models, reference):
    clean, y = table["temporal_scalp"], table["target"]
    decisions = [apply_ridge(model, inject(clean, y, a)) for a, model in zip(AMPLITUDES, models)]
    if not np.array_equal(decisions[0], apply_ridge(reference, clean)):
        raise ValueError("Zero-amplitude decisions differ from the frozen temporal model")
    sham = inject(clean, shuffled_sides(y, table["subject"]), AMPLITUDES[-1])
    return np.column_stack([*decisions, apply_ridge(models[-1], sham)])


def summarize(y, people, items, catalog, decisions):
    points = [measure(y, col, people)["macro_balanced_accuracy"] for col in decisions.T]
    boot = balanced_draws(y, decisions, people, items, catalog, DRAWS)
    levels = []
    for j, amplitude in enumerate(AMPLITUDES):
        values = boot[:, j]
        gains = values - boot[:, 0]
        row = dict(amplitude_uv=amplitude, accuracy=points[j], interval_95=np.quantile(values, [.025, .975]).tolist(),
                   gain=points[j] - points[0], gain_interval_95=np.quantile(gains, [.025, .975]).tolist())
        if amplitude:
            row.update(accuracy_adjusted_lower=float(np.quantile(values, LOWER_TAIL)),
                       gain_adjusted_lower=float(np.quantile(gains, LOWER_TAIL)))
        levels.append(row)
    return dict(people=len(np.unique(people)), trials=len(y), usable_draws=len(boot), levels=levels,
                shuffled_at_max=dict(accuracy=points[-1], interval_95=np.quantile(boot[:, -1], [.025, .975]).tolist()))


def lowest_sustained(levels, passes):
    """Use the ascending grid. Stop at the first failure while descending from the maximum."""
    passed = None
    for idx in range(len(levels) - 1, 0, -1):
        if not passes[idx]:
            break
        passed = idx
    return dict(lowest_passing_uv=levels[passed] if passed is not None else None,
                next_weaker_uv=levels[passed - 1] if passed is not None else None)


def run(same_cache, next_cache, fetch=False):
    frozen = json.loads(temporal_recall.FROZEN.read_text())
    info, train = early_recall.training_trials(same_cache, fetch, temporal_recall.features)
    for field in info:
        if json.loads(json.dumps(info[field])) != frozen[field]:
            raise ValueError(f"Training split differs from reference: {field}")
    x, y = train["temporal_scalp"], train["target"]
    models = [fit_ridge(inject(x, y, amplitude), y) for amplitude in AMPLITUDES]
    projected = np.sum(x * TEMPLATE, axis=1) / np.sum(TEMPLATE ** 2)
    ref = frozen["models"]["temporal_scalp"]
    for key in ref:
        np.testing.assert_allclose(models[0][key], ref[key], rtol=1e-10, atol=1e-12)
    cohorts, records = {}, []
    for batch, items, table, _ in early_recall.evaluation_cohorts(same_cache, next_cache, frozen, fetch,
                                                                 temporal_recall.features):
        decisions = cohort_predictions(table, models, ref)
        cohorts[batch] = summarize(table["target"], table["subject"], table["item"], items, decisions)
        rows = zip(table["subject"], table["item"], table["source_index"], table["target"], decisions)
        records.extend((batch, person, item, index, side, *preds) for person, item, index, side, preds in rows)
    detected, reaches_70 = [False], [False]
    for entries in zip(*(c["levels"][1:] for c in cohorts.values())):
        detected.append(all(e["accuracy_adjusted_lower"] > .5 and e["gain_adjusted_lower"] > 0 for e in entries))
        reaches_70.append(all(e["accuracy"] >= .7 and e["interval_95"][0] >= .6 for e in entries))
    report = dict(bin_starts_ms=list(temporal_recall.STARTS), pulse=PROFILE, amplitudes_uv=AMPLITUDES,
                  training_trials=len(y), training_projection_sd_uv=float(np.std(projected, ddof=1)),
                  bootstrap_draws=DRAWS, bootstrap_seed=519, sham_seed=610, adjusted_tail=LOWER_TAIL,
                  cohorts=cohorts, detected=detected, reaches_70_and_lower_60=reaches_70,
                  replicated_detection=lowest_sustained(AMPLITUDES, detected),
                  replicated_70=lowest_sustained(AMPLITUDES, reaches_70))
    return report, records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("same_cache", type=Path)
    parser.add_argument("next_cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Use distinct prediction and summary paths")
    result, trials = run(args.same_cache, args.next_cache, args.fetch)
    early_recall.write_json(args.output, result)
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["batch", "subject", "object", "source_index", "target", *AMPLITUDES, "shuffled_8"])
            writer.writerows(trials)
