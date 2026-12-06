"""Translate a fixed-amplitude scalp pulse in time and score a synchronized classifier."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools import early_recall, temporal_recall
from tools.late_voltage import crossed_hit_draws
from tools.recognition import apply_ridge, fit_ridge
from tools.signal_injection import DRAWS, PROFILE, inject

AMPLITUDE = 1.375
WIDTHS = (*range(0, 201, 20), 300, 400)
STEP = 4
OFFSETS = np.arange(-max(WIDTHS), max(WIDTHS) + STEP, STEP)
TAIL = .05 / (2 * (3 * len(WIDTHS) - 1))
SIMULATIONS = 1000


def shifted_template(offset):
    """Mean unit pair difference in each feature bin after a sample-aligned translation."""
    if offset % STEP or abs(offset) > max(WIDTHS):
        raise ValueError("Offset is outside the predeclared grid")
    bins = np.asarray(temporal_recall.STARTS)
    means = np.zeros(len(bins))
    for original, height in PROFILE.items():
        start = original + offset
        overlap = np.minimum(bins + 100, start + 100) - np.maximum(bins, start)
        means += height * np.maximum(overlap, 0) / 100
    return np.repeat(means, 4)


def predictions(table, model):
    x, y = table["temporal_scalp"], table["target"]
    sign = (2 * y - 1)[:, None]
    shifted = [apply_ridge(model, x + sign * (AMPLITUDE * shifted_template(d))) for d in OFFSETS]
    return apply_ridge(model, x), np.column_stack(shifted)


def trial_weights(y, ids):
    weights = np.zeros(len(y))
    for person in np.unique(ids):
        person_rows = ids == person
        counts = np.bincount(y[person_rows], minlength=2)
        if counts.min() > 0:
            weights[person_rows] = .5 / counts[y[person_rows]]
    return weights / weights.sum()


def interval(point, values, *, adjusted=True):
    result = dict(estimate=float(point), interval_95=np.quantile(values, [.025, .975]).tolist())
    if adjusted:
        result["lower_adjusted"] = float(np.quantile(values, TAIL))
    return result


def summarize(table, items, clean, shifted):
    y, ids = table["target"], table["subject"]
    weights = trial_weights(y, ids)
    hits = shifted == y[:, None]
    sums = [clean == y]
    denominators = [1]
    simulations = []
    rng = np.random.default_rng(611)
    for width in WIDTHS:
        offsets = np.flatnonzero(np.abs(OFFSETS) <= width)
        sums.append(hits[:, offsets].sum(axis=1))
        denominators.append(len(offsets))
        # Only this descriptive simulation draws one offset per trial. Inference
        # below integrates over the full grid before resampling people and items.
        columns = rng.integers(offsets[0], offsets[-1] + 1, size=(SIMULATIONS, len(y)))
        samples = np.sum(weights * hits[np.arange(len(y)), columns], axis=1)
        simulations.append(dict(mean=float(samples.mean()), central_95=np.quantile(samples, [.025, .975]).tolist()))
    counts = np.column_stack(sums)
    k = np.asarray(denominators[1:])
    # Subtract integer hit counts before averaging: an exactly zero paired
    # change must stay zero when its confidence bound is tested against zero.
    gains = counts[:, 1:] - counts[:, [0]] * k
    losses = counts[:, [1]] * k - counts[:, 1:]
    pooled = np.column_stack([counts, gains, losses])
    scales = np.concatenate([denominators, k, k])
    point = np.sum(weights[:, None] * pooled, axis=0) / scales
    boot = crossed_hit_draws(y, pooled, ids, table["item"], items, DRAWS) / scales
    levels = []
    for j, width in enumerate(WIDTHS, 1):
        levels.append(dict(max_offset_ms=width, possible_offsets=denominators[j],
                           accuracy=interval(point[j], boot[:, j]),
                           gain_over_clean=interval(point[j + len(k)], boot[:, j + len(k)]),
                           loss_from_aligned=interval(point[j + 2*len(k)], boot[:, j + 2*len(k)], adjusted=width > 0),
                           random_realizations=simulations[j-1]))
    return dict(people=len(np.unique(ids)), trials=len(y), usable_draws=len(boot),
                clean=interval(point[0], boot[:, 0], adjusted=False), levels=levels)


def continuous_range(passes):
    first_failure = next((i for i, passed in enumerate(passes) if not passed), len(WIDTHS))
    return dict(last_passing_ms=WIDTHS[first_failure - 1] if first_failure else None,
                first_failing_ms=WIDTHS[first_failure] if first_failure < len(WIDTHS) else None)


def run(same_cache, next_cache, fetch=False):
    frozen = json.loads(temporal_recall.FROZEN.read_text())
    split, train = early_recall.training_trials(same_cache, fetch, temporal_recall.features)
    if any(json.loads(json.dumps(value)) != frozen[key] for key, value in split.items()):
        raise ValueError("Training split differs from the original recall experiment")
    y = train["target"]
    model = fit_ridge(inject(train["temporal_scalp"], y, AMPLITUDE), y)
    cohorts, rows = {}, []
    for batch, items, table, _ in early_recall.evaluation_cohorts(
            same_cache, next_cache, frozen, fetch, temporal_recall.features):
        clean, shifted = predictions(table, model)
        cohorts[batch] = summarize(table, items, clean, shifted)
        keys = [table[k] for k in ("subject", "item", "source_index", "target")]
        rows.extend((batch, p, item, idx, side, c, *d) for p, item, idx, side, c, d in zip(*keys, clean, shifted))
    passes, reaches_70, declines = [], [], []
    for pair in zip(*(c["levels"] for c in cohorts.values())):
        passes.append(all(r["accuracy"]["lower_adjusted"] > .5 and r["gain_over_clean"]["lower_adjusted"] > 0 for r in pair))
        reaches_70.append(all(r["accuracy"]["estimate"] >= .7 and r["accuracy"]["interval_95"][0] >= .6 for r in pair))
        if pair[0]["max_offset_ms"] and all(r["loss_from_aligned"]["lower_adjusted"] > 0 for r in pair):
            declines.append(pair[0]["max_offset_ms"])
    report = dict(amplitude_uv=AMPLITUDE, offset_step_ms=STEP, widths_ms=WIDTHS, training_trials=len(y),
                  bootstrap_draws=DRAWS, bootstrap_seed=519, lower_tail=TAIL, random_experiments=SIMULATIONS,
                  random_seed=611, cohorts=cohorts, replicated_detection=continuous_range(passes),
                  replicated_70=continuous_range(reaches_70), first_replicated_loss_ms=next(iter(declines), None))
    return report, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("same_cache", type=Path)
    parser.add_argument("next_cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Choose distinct summary and predictions paths")
    result, trials = run(args.same_cache, args.next_cache, args.fetch)
    early_recall.write_json(args.output, result)
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["batch", "subject", "object", "source_index", "target", "no_pulse", *OFFSETS])
            writer.writerows(trials)
