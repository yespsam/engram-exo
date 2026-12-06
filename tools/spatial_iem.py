"""Reconstruct experiment 1 alpha tuning, then predict single held-out recalls."""
import argparse
import csv
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from scipy.signal import filtfilt, hilbert

from tools.early_recall import permutation_test
from tools.recognition import fit_ridge, ridge_scores
from tools.recognition_objects import crossed_interval
from tools.spatial_recall import LOCK, item_split, measure, read_day_two, side, source_file

N_BINS = 8
SCALP = "PO3 PO4 F3 F4 C3 C4 P3 P4 O1 O2 OL OR T3 T4 T5 T6 POz Cz Fz Pz".split()
OFFSETS = np.arange(-180, 180, 45)
# Eight copies of the published half-sinusoid, peaking at the bin they represent.
BASIS = np.abs(np.cos(np.pi * (np.arange(8)[:, None] - np.arange(8)) / 8)) ** 7
RIGHT = np.array([0, 1, 6, 7])


def alpha_filter():
    """Type II symmetric 94-tap least-squares FIR matching the author's eegfilt design."""
    harmonics = np.arange(47) + .5

    def integral(k, low, high):
        # Integral of cos(k*w) from low to high, including k=0.
        return high * np.sinc(k * high / np.pi) - low * np.sinc(k * low / np.pi)

    difference = harmonics[:, None] - harmonics
    total = harmonics[:, None] + harmonics
    gram = np.zeros((47, 47))
    for low, high in ((0, 6.8), (8, 12), (13.8, 125)):
        lo, hi = np.pi * low / 125, np.pi * high / 125
        gram += .5 * (integral(difference, lo, hi) + integral(total, lo, hi))
    rhs = integral(harmonics, np.pi * 8 / 125, np.pi * 12 / 125)
    half = np.linalg.solve(gram, rhs) / 2
    return np.r_[half[::-1], half]


def total_power(record, trials, channels, *, pre_response):
    times = record["times"]
    stop = np.searchsorted(times, 1250) if pre_response else len(times)
    window = (times[:stop] >= 588) & (times[:stop] < 1250)
    taps = alpha_filter()
    shape = (len(trials), len(channels), int(window.sum()))
    out = np.empty(shape[:2] if pre_response else shape)
    for start in range(0, len(trials), 32):
        block = trials[start:start + 32]
        wave = record["data"][:, :, :stop][np.ix_(block, channels, np.arange(stop))]
        filtered = filtfilt(taps, [1.], wave, axis=-1, padlen=3 * (len(taps) - 1))
        power = np.abs(hilbert(filtered, axis=-1)[..., window]) ** 2
        out[start:start + len(block)] = power.mean(axis=-1) if pre_response else power
    if not np.isfinite(out).all():
        raise ValueError("Non-finite alpha power")
    return out


def weights(bin_means):
    # With balanced calibration bins this is the least-squares fit of the original design.
    return np.einsum("ab,...be->...ae", np.linalg.inv(BASIS), bin_means)


def inverse_weights(matrix):
    # Truncate tiny singular values and contract explicitly for both stacks and single matrices.
    u, singular, vh = np.linalg.svd(matrix, full_matrices=False)
    keep = singular > 1e-12 * singular[..., :1]
    reciprocal = np.divide(1., singular, where=keep, out=np.zeros_like(singular))
    return np.einsum("...ki,...k,...jk->...ij", vh, reciprocal, u)


def folded_slope(curve):
    folded = np.stack((curve[..., 0], (curve[..., 1] + curve[..., 7]) / 2,
                       (curve[..., 2] + curve[..., 6]) / 2, (curve[..., 3] + curve[..., 5]) / 2,
                       curve[..., 4]), axis=-1)
    return np.sum(folded * np.arange(-2, 3), axis=-1) / 10


def tuning_curve(power, bins, seed):
    groups = [np.flatnonzero(bins == b) for b in range(N_BINS)]
    per_bin = min(map(len, groups)) // 3
    if not per_bin:
        raise ValueError("Too few trials to balance three folds")
    rng = np.random.default_rng(seed)
    curves = []
    for _ in range(10):
        blocks = np.empty((3, power.shape[-1], 8, power.shape[1]))
        for b, group in enumerate(groups):
            folds = rng.permutation(group)[:3 * per_bin].reshape(3, per_bin)
            for f, rows in enumerate(folds):
                blocks[f, :, b] = power[rows].mean(axis=0).T
        for f in range(3):
            training = (blocks[(f + 1) % 3] + blocks[(f + 2) % 3]) / 2
            decoder = inverse_weights(weights(training))
            responses = np.einsum("tbe,tec->tbc", blocks[f], decoder)
            aligned = [np.roll(responses[:, b, :], 4 - b, axis=-1) for b in range(8)]
            curves.append(np.mean(aligned, axis=(0, 1)))
    return np.mean(curves, axis=0), per_bin


def fixed_occurrences(names, train_items, test_items, repetitions):
    """Select chronological repetitions before consulting trial quality or labels."""
    take = np.asarray(repetitions, dtype=int)
    if not len(take) or take[0] < 1 or np.any(np.diff(take) <= 0):
        raise ValueError("Test repetitions must be positive and strictly increasing")
    train, test = [], []
    for item in train_items:
        rows = np.flatnonzero(names == item)
        if len(rows) < 4:
            raise ValueError("Missing calibration repetition")
        train.extend(rows[:4])
    for item in test_items:
        rows = np.flatnonzero(names == item)
        if len(rows) < take[-1]:
            raise ValueError("Missing required test repetition")
        test.append(rows[take - 1])
    test = np.stack(test)
    if set(train_items) & set(test_items) or max(train) >= test.min():
        raise ValueError("Training and evaluation overlap in object or time")
    return np.sort(train), test[np.argsort(test[:, 0])]


def held_trial_groups(record, train_items, test_items, repetitions):
    """Keep or discard a whole test group."""
    train, test = fixed_occurrences(record["names"], train_items, test_items, repetitions)
    target, click = side(record["angles"]), side(record["clicks"])

    def clean(groups, require_click):
        good = groups[(record["artifact"][groups] == 0).all(axis=1)]
        known = good[(target[good] >= 0).all(axis=1)]
        keep = known[(click[known] >= 0).all(axis=1)] if require_click else known
        audit = dict(candidates=len(groups), artifact=len(groups) - len(good), unknown_target=len(good) - len(known),
                     unknown_click=len(known) - len(keep), included=len(keep))
        return keep, audit

    tr, train_counts = clean(np.asarray(train)[:, None], False)
    te, test_counts = clean(test, True)
    return tr[:, 0], te, dict(train=train_counts, test=test_counts)


def held_trials(record, train_items, test_items):
    train, test, audit = held_trial_groups(record, train_items, test_items, [6])
    return train, test[:, 0], audit


def direction_channels(train_power, bins, test_power):
    if set(bins) != set(range(N_BINS)):
        raise ValueError("Training lacks a direction bin")
    bin_means = np.stack([train_power[bins == b].mean(axis=0) for b in range(N_BINS)])
    decoder = inverse_weights(weights(bin_means))
    return np.einsum("te,ec->tc", test_power, decoder)


def trial_scores(record, scalp, eyes, train, test):
    rows = np.r_[train, test]
    power = total_power(record, rows, scalp + eyes, pre_response=True)
    bins = record["position_bins"][train]
    channels = direction_channels(power[:len(train), :20], bins, power[len(train):, :20])
    right = channels[:, RIGHT].sum(axis=1)
    scalp_score = right - channels[:, 2:6].sum(axis=1)

    def eye_mean(start, stop):
        times = np.flatnonzero((record["times"] >= start) & (record["times"] < stop))
        return record["data"][np.ix_(rows, eyes, times)].mean(axis=-1)

    eye_x = np.column_stack([np.log(power[:, 20:]), eye_mean(588, 1250) - eye_mean(-200, 0)])
    eye_model = fit_ridge(eye_x[:len(train)], side(record["angles"][train]))
    return scalp_score, ridge_scores(eye_model, eye_x[len(train):])


def single_trial(record, scalp, eyes, train_items, test_items):
    train, test, audit = held_trials(record, train_items, test_items)
    scalp_score, eye_score = trial_scores(record, scalp, eyes, train, test)
    target = side(record["angles"])
    return dict(indices=test, items=record["names"][test], target=target[test], click=side(record["clicks"][test]),
                scalp=(scalp_score >= 0).astype(int), ocular=(eye_score >= 0).astype(int)), audit


def person_result(args):
    cache, person, spec, fetch, train_items, test_items = args
    record = read_day_two(source_file(cache, person, spec, fetch))
    labels = list(record["labels"])
    if set(labels[:20]) != set(SCALP) or labels[20:].count("HEOG") != 1 or labels[20:].count("VEOG") != 1:
        raise ValueError("Unexpected scalp or ocular montage")
    if (item_split(record["names"]) != (train_items, test_items)
            or not np.array_equal(record["position_bins"], np.floor(record["angles"] % 360 / 45).astype(int))):
        raise ValueError("Unexpected object partition or published angle bins")
    good = np.flatnonzero(record["artifact"] == 0)
    power = total_power(record, good, list(range(20)), pre_response=False)
    curve, per_bin = tuning_curve(power, record["position_bins"][good], 519 + person)
    del power
    table, audit = single_trial(record, list(range(20)), [labels.index("HEOG"), labels.index("VEOG")], train_items, test_items)
    details = dict(clean_trials=len(good), per_bin_per_fold=per_bin, curve=curve.tolist(),
                   slope=float(folded_slope(curve)), single_trial_audit=audit)
    return person, details, table


def run(cache, *, fetch=False, jobs=1):
    specs = json.loads(LOCK.read_text())
    source = json.loads((LOCK.parents[1] / "docs" / "spatial-recall-result.json").read_text())
    people = sorted(map(int, specs))
    if len(people) != 27 or jobs < 1:
        raise ValueError("Expected 27 participants and at least one worker")
    cache.mkdir(parents=True, exist_ok=True)
    train, test = source["train_items"], source["test_items"]
    args = [(cache, p, specs[str(p)], fetch, train, test) for p in people]
    if jobs == 1:
        results = [person_result(arg) for arg in args]
    else:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(person_result, args))
    details = {p: d for p, d, _ in results}
    curves = np.array([d["curve"] for d in details.values()])
    curve = curves.mean(axis=0)
    slopes = folded_slope(curves)
    rng = np.random.default_rng(519)
    sample = rng.choice(slopes, (10000, len(people)), replace=True).mean(axis=1)
    ci = np.quantile(sample, [.025, .975]).tolist()
    group = dict(offset_degrees=OFFSETS.tolist(), mean_curve=curve.tolist(),
                 curve_sem=(curves.std(axis=0, ddof=1) / np.sqrt(len(people))).tolist(),
                 mean_slope=float(slopes.mean()), slope_interval_95=ci, positive_people=int((slopes > 0).sum()),
                 reproduced_pattern=bool(np.argmax(curve) == 4 and ci[0] > 0))
    ids = np.concatenate([np.full(len(t["target"]), p) for p, _, t in results])
    table = {k: np.concatenate([t[k] for _, _, t in results]) for k in results[0][2]}
    y, items = table["target"], table["items"]
    strata = dict.fromkeys(test, "ring")
    scores = {}
    for k in ("scalp", "ocular", "click"):
        m = measure(y, table[k], ids)
        scores[k] = dict(accuracy=m["macro_balanced_accuracy"], confusion=m["pooled_confusion"],
                         interval=crossed_interval(y, table[k], ids, items, strata, test))
    paired = crossed_interval(y, table["scalp"], ids, items, strata, test, baseline_predictions=table["ocular"])
    individual = dict(scores=scores, scalp_minus_ocular=scores["scalp"]["accuracy"] - scores["ocular"]["accuracy"],
                      paired_interval=paired, permutation=permutation_test(y, table["scalp"], ids),
                      tested=len(y), at_numeric_target=bool(scores["scalp"]["accuracy"] >= .70
                          and scores["scalp"]["interval"]["percentile_95"][0] >= .60))
    return dict(dataset="Sutterer et al. 2019 experiment 1 day 2", group=group, single_trial=individual,
                class_order=["left", "right"], participants=details), zip(ids, items, table["indices"], y,
                table["click"], table["scalp"], table["ocular"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--predictions", type=Path)
    parser.add_argument("--jobs", type=int, default=1, help="parallel participants (more memory per worker)")
    parser.add_argument("--fetch", action="store_true", help="fetch missing or damaged pinned experiment 1 MAT files")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Choose distinct output files")
    report, rows = run(args.cache, fetch=args.fetch, jobs=args.jobs)
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["subject", "object", "source_index_zero_based", "true_side", "clicked_side", "scalp", "ocular"])
            writer.writerows(rows)
