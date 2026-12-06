"""Compare fixed, simulator-timed and EEG-estimated windows on identical mixed traces."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools import early_recall, pulse_jitter, temporal_recall
from tools.late_voltage import crossed_hit_draws
from tools.recognition import apply_ridge, fit_ridge
from tools.signal_injection import inject
from tools.spatial_transfer import paired_window

OFFSETS = pulse_jitter.OFFSETS
WIDTHS = pulse_jitter.WIDTHS
STEP = pulse_jitter.STEP
TICKS = np.arange(100, 1200, STEP)
BIN = 100 // STEP
METHODS = ("fixed", "known", "estimated")
CONTRASTS = (("known", "fixed"), ("estimated", "fixed"), ("known", "estimated"))
TAIL = .025 / (len(WIDTHS) * len(CONTRASTS) * 2)
PREFERENCE = np.lexsort((OFFSETS, np.abs(OFFSETS)))


def traces(record, trials):
    """Cue-baselined differences for four posterior pairs, in successive 4 ms cells."""
    times = record["times"]
    channels = record["channels"][:8]

    def window(start, stop):
        if times[1] - times[0] == 2:
            return paired_window(record["data"], trials, channels, times, start, stop)
        samples = np.flatnonzero((times >= start) & (times < stop))
        if not np.array_equal(times[samples], np.arange(start, stop, STEP)):
            raise ValueError("Incomplete 250 Hz observation window")
        return record["data"][np.ix_(trials, channels, samples)]

    wave = window(100, 1200) - window(-200, 0).mean(axis=2, keepdims=True)
    pairs = (wave[:, ::2] - wave[:, 1::2]).transpose(0, 2, 1)
    if not np.isfinite(pairs).all():
        raise ValueError("Non-finite samples in included recall")
    return dict(trace=pairs)


def pulse_bank():
    relative = TICKS[None, :] - OFFSETS[:, None]
    shape = .5 * ((relative >= 500) & (relative < 800)) + .5 * ((relative >= 600) & (relative < 700))
    return pulse_jitter.AMPLITUDE * shape


def locator_scores(waves):
    """Direction-agnostic template projection before training-only standardization."""
    mean_pair = waves.mean(axis=2)
    integral = np.pad(mean_pair.cumsum(axis=1), ((0, 0), (1, 0)))
    first = (500 - TICKS[0] + OFFSETS) // STEP
    # Outer three bins get one weight each and the middle bin a second weight.
    weighted = (integral[:, first+3*BIN] - integral[:, first]
                + integral[:, first+2*BIN] - integral[:, first+BIN]) / (4*BIN)
    return weighted - mean_pair.mean(axis=1, keepdims=True)


def estimate_offsets(waves, calibration):
    mean, scale = calibration
    magnitude = np.abs((locator_scores(waves) - mean) / scale)
    return OFFSETS[PREFERENCE[np.argmax(magnitude[:, PREFERENCE], axis=1)]]


def aligned_features(integral, offsets, fill):
    """Read whole-wave windows at their translated positions, with neutral missing cells."""
    starts = np.arange(0, len(TICKS), BIN) + offsets[:, None] // STEP
    lo = np.clip(starts, 0, len(TICKS))
    hi = np.clip(starts + BIN, 0, len(TICKS))
    row = np.arange(len(starts))[:, None]
    sums = integral[row, hi] - integral[row, lo]
    missing = (BIN - hi + lo)[:, :, None]
    return ((sums + missing * fill.reshape(1, -1, 4)) / BIN).reshape(len(starts), -1)


def decode(waves, model, calibration, known_offsets=None):
    predicted_time = estimate_offsets(waves, calibration)
    integral = np.pad(waves.cumsum(axis=1), ((0, 0), (1, 0), (0, 0)))
    def read(offsets):
        return apply_ridge(model, aligned_features(integral, offsets, model["mean"]))
    decisions = dict(fixed=read(np.zeros(len(waves), dtype=int)), estimated=read(predicted_time))
    if known_offsets is not None:
        decisions["known"] = read(known_offsets)
    return decisions, predicted_time


def score_trials(table, model, calibration):
    n = len(table["target"])
    decisions = {m: np.empty((n, len(OFFSETS)), dtype=np.int8) for m in METHODS}
    timings = np.empty((n, len(OFFSETS)), dtype=np.int16)
    bank = pulse_bank()[:, :, None]
    for i, (background, side) in enumerate(zip(table["trace"], table["target"])):
        mixed = background + (2 * side - 1) * bank
        views, timings[i] = decode(mixed, model, calibration, OFFSETS)
        for method in METHODS:
            decisions[method][i] = views[method]
    clean, _ = decode(table["trace"], model, calibration)
    return decisions, timings, clean


def summarize(table, items, decisions, timings, clean):
    y, ids = table["target"], table["subject"]
    weight = pulse_jitter.trial_weights(y, ids)
    hits = {m: decisions[m] == y[:, None] for m in METHODS}
    columns = [clean[m] == y for m in ("fixed", "estimated")]
    scales = [1, 1]
    timing_stats = []
    for width in WIDTHS:
        keep = np.abs(OFFSETS) <= width
        count = int(keep.sum())
        totals = {m: hits[m][:, keep].sum(axis=1) for m in METHODS}
        columns.extend(totals.values())
        columns.extend(totals[a] - totals[b] for a, b in CONTRASTS)
        scales.extend([count] * (len(METHODS) + len(CONTRASTS)))
        errors = np.abs(timings[:, keep] - OFFSETS[keep])
        timing_stats.append(dict(mae_ms=float(np.sum(weight * errors.mean(axis=1))),
                                 within_40=float(np.sum(weight * (errors <= 40).mean(axis=1))),
                                 zero_mae_ms=float(np.abs(OFFSETS[keep]).mean()),
                                 zero_within_40=float((np.abs(OFFSETS[keep]) <= 40).mean())))
    totals = np.column_stack(columns)
    point = np.sum(weight[:, None] * totals, axis=0) / scales
    boot = crossed_hit_draws(y, totals, ids, table["item"], items, pulse_jitter.DRAWS) / scales
    def estimate(index):
        return pulse_jitter.interval(point[index], boot[:, index], adjusted=False)
    levels = []
    for j, width in enumerate(WIDTHS):
        i = 2 + j * (len(METHODS) + len(CONTRASTS))
        acc = {m: estimate(i+k) for k, m in enumerate(METHODS)}
        paired = {}
        for k, (a, b) in enumerate(CONTRASTS, i+len(METHODS)):
            summary = estimate(k)
            summary["family_interval"] = np.quantile(boot[:, k], [TAIL, 1-TAIL]).tolist()
            paired[f"{a}_minus_{b}"] = summary
        levels.append(dict(width_ms=width, accuracy=acc, contrasts=paired, timing=timing_stats[j]))
    return dict(trials=len(y), people=len(np.unique(ids)), usable_draws=len(boot), levels=levels,
                no_injection=dict(fixed=estimate(0), estimated=estimate(1)))


def run(same_cache, next_cache, fetch=False):
    frozen = json.loads(temporal_recall.FROZEN.read_text())
    split, train = early_recall.training_trials(same_cache, fetch, traces)
    if any(json.loads(json.dumps(v)) != frozen[k] for k, v in split.items()):
        raise ValueError("Training split differs from frozen recall experiment")
    y, wave = train["target"], train["trace"]
    bins = wave.reshape(len(y), -1, BIN, 4).mean(axis=2).reshape(len(y), -1)
    model = fit_ridge(inject(bins, y, pulse_jitter.AMPLITUDE), y)
    template_scores = locator_scores(wave)
    calibration = template_scores.mean(axis=0), template_scores.std(axis=0)
    if np.any(calibration[1] <= 0):
        raise ValueError("Zero training variation in a timing candidate")
    cohorts, records = {}, {}
    for batch, items, table, _ in early_recall.evaluation_cohorts(same_cache, next_cache, frozen, fetch, traces):
        decisions, timings, clean = score_trials(table, model, calibration)
        cohorts[batch] = summarize(table, items, decisions, timings, clean)
        keys = [table[k] for k in ("subject", "item", "source_index", "target")]
        records[batch] = (list(zip(*keys)), decisions, timings, clean)
    pairs = list(zip(cohorts["same_day"]["levels"], cohorts["next_day"]["levels"]))
    ranges = {}
    for method in METHODS:
        passes = [all(level["accuracy"][method]["estimate"] >= .7 and level["accuracy"][method]["interval_95"][0] >= .6
                      for level in pair) for pair in pairs]
        ranges[method] = pulse_jitter.continuous_range(passes)
    report = dict(amplitude_uv=pulse_jitter.AMPLITUDE, training_trials=len(y), candidate_offsets_ms=OFFSETS.tolist(),
                  widths_ms=WIDTHS, focus_ms=200, bootstrap_draws=pulse_jitter.DRAWS, seed=519, paired_tail=TAIL,
                  cohorts=cohorts, ranges_70=ranges)
    return report, records


def write_predictions(path, records):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["batch", "subject", "object", "source_index", "side", "offset_ms", "estimated_ms",
                         *METHODS, "clean_fixed", "clean_estimated"])
        for batch, (keys, decisions, timing, clean) in records.items():
            for i, identity in enumerate(keys):
                writer.writerows((batch, *identity, d, timing[i,j], *(decisions[m][i,j] for m in METHODS),
                                  clean["fixed"][i], clean["estimated"][i]) for j, d in enumerate(OFFSETS))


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
    report, rows = run(args.same_cache, args.next_cache, args.fetch)
    early_recall.write_json(args.output, report)
    if args.predictions:
        write_predictions(args.predictions, rows)
