"""Group-level tuning and crossed uncertainty for frozen, held-out direction scores."""
import numpy as np
from scipy.stats import rankdata

from tools.spatial_iem import OFFSETS, folded_slope


def aligned(vectors, bins):
    indices = (bins[:, None] + OFFSETS // 45) % 8
    return np.take_along_axis(vectors, indices, axis=1)


def tuning_metrics(vectors, bins, subjects, item_indices, n_items, *, draws=10000, shuffles=2000):
    result, _ = tuning_with_draws(vectors, bins, subjects, item_indices, n_items, draws=draws, shuffles=shuffles)
    return result


def tuning_with_draws(vectors, bins, subjects, item_indices, n_items, *, draws=10000, shuffles=2000):
    """Return the tuning report and ordered crossed draws for matched contrasts."""
    ranks = rankdata(vectors, method="average", axis=1)
    peak = vectors.argmax(axis=1)
    people = np.unique(subjects)
    rng = np.random.default_rng(519)
    pw = rng.multinomial(len(people), np.full(len(people), 1 / len(people)), draws)
    iw = rng.multinomial(n_items, np.full(n_items, 1 / n_items), draws)
    perm_rng = np.random.default_rng(519)
    boot_num = np.zeros(draws)
    boot_den = np.zeros(draws)
    perm = np.zeros(shuffles)
    observed, baseline, hits, chance = [], [], [], []
    details = {}
    for j, p in enumerate(people):
        mask = subjects == p
        b, r = bins[mask], ranks[mask]
        n = len(b)
        observed.append(aligned(r, b).mean(axis=0))
        baseline.append(aligned(np.broadcast_to(r.mean(axis=0), r.shape), b).mean(axis=0))
        slope = float(folded_slope(observed[-1] - baseline[-1]))
        details[int(p)] = dict(groups=n, adjusted_slope=slope)

        # Each entry is the slope of a trial's ranks if a given direction were the truth.
        possible = np.column_stack([folded_slope(aligned(r, np.full(n, k))) for k in range(8)])
        shuffled = perm_rng.permuted(np.broadcast_to(b, (shuffles, n)), axis=1)
        perm += possible[np.arange(n), shuffled].mean(axis=1) - folded_slope(baseline[-1])

        # Recompute both the person's mean profile and bin frequencies for each item draw.
        w = iw[:, item_indices[mask]]
        totals = w.sum(axis=1)
        freq = w / np.maximum(totals, 1)[:, None]
        sampled_scores = np.einsum("di,ik->dk", freq, possible)
        sampled_bins = np.einsum("di,ik->dk", freq, b[:, None] == np.arange(8))
        expected = np.sum(sampled_scores * sampled_bins, axis=1)
        actual = np.einsum("di,i->d", freq, possible[np.arange(n), b])
        weights = pw[:, j] * (totals > 0)
        boot_num += weights * (actual - expected)
        boot_den += weights

        # All possible within-person pairings give the chance rates with observed margins.
        distance = np.abs((peak[mask][:, None] - b + 4) % 8 - 4)
        hits.append([(distance.diagonal() <= radius).mean() for radius in (0, 1)])
        chance.append([(distance <= radius).mean() for radius in (0, 1)])

    curve, null = np.mean(observed, axis=0), np.mean(baseline, axis=0)
    excess = curve - null
    primary = float(folded_slope(excess))
    boot = boot_num[boot_den > 0] / boot_den[boot_den > 0]
    interval = np.quantile(boot, [.025, .975]).tolist()
    prob = (1 + int(np.count_nonzero(perm / len(people) >= primary - 1e-12))) / (1 + shuffles)
    at_center = bool(excess[4] > np.max(np.delete(excess, 4)))
    return dict(offset_degrees=OFFSETS.tolist(), observed_rank=curve.tolist(), baseline_rank=null.tolist(),
                excess_rank=excess.tolist(), adjusted_slope=primary, slope_interval_95=interval,
                bootstrap_draws=len(boot), permutation_draws=shuffles, one_sided_p=prob,
                center_unique_peak=at_center, direction_peak_supported=bool(at_center and interval[0] > 0 and prob < .05),
                peak_hit=dict(exact_and_within_one=np.mean(hits, axis=0).tolist(),
                              random_pairing=np.mean(chance, axis=0).tolist()), participants=details), boot
