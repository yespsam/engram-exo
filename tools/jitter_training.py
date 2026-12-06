"""Compare synchronized and timing-augmented pulse training on identical held-out EEG."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools import early_recall, pulse_jitter, temporal_recall
from tools.late_voltage import crossed_hit_draws
from tools.recognition import fit_ridge

TRAIN_WIDTH = 100
TRAIN_OFFSETS = tuple(range(-TRAIN_WIDTH, TRAIN_WIDTH + 1, pulse_jitter.STEP))
WIDTHS = pulse_jitter.WIDTHS
PAIRED_TAIL = .025 / (2 * len(WIDTHS))


def fit_shifted(x, y, offsets):
    # Each original trial contributes one unit of loss, averaged over its shifts.
    # The default fitter sums losses, so multiplying the penalty by the number
    # of copies produces the same optimum with the expanded design matrix.
    signs = (2 * y - 1)[:, None]
    views = [x + signs * (pulse_jitter.AMPLITUDE * pulse_jitter.shifted_template(d)) for d in offsets]
    return fit_ridge(np.concatenate(views), np.tile(y, len(views)), penalty=len(views))


def hit_totals(y, predictions):
    hits = predictions == y[:, None]
    return np.column_stack([hits[:, np.abs(pulse_jitter.OFFSETS) <= j].sum(axis=1) for j in WIDTHS])


def paired_results(table, items, aligned, trained):
    y, ids = table["target"], table["subject"]
    old_clean, old_shifted = aligned
    new_clean, new_shifted = trained
    old, new = hit_totals(y, old_shifted), hit_totals(y, new_shifted)
    # Subtract within trial and offset before resampling original people and items.
    counts = np.column_stack([old_clean == y, new_clean == y, old, new, new - old])
    k = 2 * np.asarray(WIDTHS) // pulse_jitter.STEP + 1
    denominators = np.r_[1, 1, k, k, k]
    point = np.sum(pulse_jitter.trial_weights(y, ids)[:, None] * counts, axis=0) / denominators
    boot = crossed_hit_draws(y, counts, ids, table["item"], items, pulse_jitter.DRAWS) / denominators

    def estimate(index):
        return pulse_jitter.interval(point[index], boot[:, index], adjusted=False)

    levels = []
    for idx, width in enumerate(WIDTHS, 2):
        gain_idx = idx + 2*len(WIDTHS)
        gain = estimate(gain_idx)
        gain["family_interval"] = np.quantile(boot[:, gain_idx], [PAIRED_TAIL, 1 - PAIRED_TAIL]).tolist()
        levels.append(dict(max_offset_ms=width, aligned_training=estimate(idx),
                           jitter_training=estimate(idx + len(WIDTHS)), paired_gain=gain))
    return dict(people=len(np.unique(ids)), trials=len(y), usable_draws=len(boot), levels=levels,
                no_injection=dict(aligned_training=estimate(0), jitter_training=estimate(1)))


def run(same_cache, next_cache, fetch=False):
    frozen = json.loads(temporal_recall.FROZEN.read_text())
    split, train = early_recall.training_trials(same_cache, fetch, temporal_recall.features)
    if any(json.loads(json.dumps(v)) != frozen[k] for k, v in split.items()):
        raise ValueError("Training split differs from frozen recall experiment")
    x, y = train["temporal_scalp"], train["target"]
    aligned = fit_shifted(x, y, (0,))
    trained = fit_shifted(x, y, TRAIN_OFFSETS)
    cohorts, rows = {}, []
    for batch, items, table, _ in early_recall.evaluation_cohorts(
            same_cache, next_cache, frozen, fetch, temporal_recall.features):
        old = pulse_jitter.predictions(table, aligned)
        new = pulse_jitter.predictions(table, trained)
        cohorts[batch] = paired_results(table, items, old, new)
        keys = [table[k] for k in ("subject", "item", "source_index", "target")]
        for name, (clean, shifted) in (("aligned_training", old), ("jitter_training", new)):
            rows.extend((batch, name, p, item, idx, side, c, *d)
                        for p, item, idx, side, c, d in zip(*keys, clean, shifted))
    ranges = {}
    paired_levels = list(zip(cohorts["same_day"]["levels"], cohorts["next_day"]["levels"]))
    for model in ("aligned_training", "jitter_training"):
        passes = [all(level[model]["estimate"] >= .70 and level[model]["interval_95"][0] >= .60
                      for level in pair) for pair in paired_levels]
        ranges[model] = pulse_jitter.continuous_range(passes)
    reliable = [pair[0]["max_offset_ms"] for pair in paired_levels
                if all(level["paired_gain"]["family_interval"][0] > 0 for level in pair)]
    report = dict(amplitude_uv=pulse_jitter.AMPLITUDE, train_offsets_ms=TRAIN_OFFSETS,
                  training_trials=len(y), augmented_views=len(y)*len(TRAIN_OFFSETS),
                  widths_ms=WIDTHS, step_ms=pulse_jitter.STEP, bootstrap_seed=519,
                  bootstrap_draws=pulse_jitter.DRAWS, paired_tail=PAIRED_TAIL,
                  cohorts=cohorts, ranges_70=ranges, replicated_gain_at_ms=reliable)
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
        parser.error("Choose distinct summary and prediction paths")
    result, trials = run(args.same_cache, args.next_cache, args.fetch)
    early_recall.write_json(args.output, result)
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["batch", "model", "subject", "object", "source_index", "target", "no_pulse",
                             *pulse_jitter.OFFSETS])
            writer.writerows(trials)
