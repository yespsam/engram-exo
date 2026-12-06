import unittest

try:
    import numpy as np
    from tools.pulse_alignment import (BIN, OFFSETS, TICKS, aligned_features, decode, estimate_offsets,
                                       locator_scores, pulse_bank, traces)
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class PulseAlignmentTests(unittest.TestCase):
    def test_locator_recovers_positive_and_negative_pulses_and_breaks_ties_at_zero(self):
        bank = np.repeat(pulse_bank()[:, :, None], 4, axis=2)
        calibration = np.zeros(len(OFFSETS)), np.ones(len(OFFSETS))
        for waves in (bank, -bank):
            np.testing.assert_array_equal(estimate_offsets(waves, calibration), OFFSETS)
        np.testing.assert_array_equal(estimate_offsets(np.zeros_like(bank[:2]), calibration), [0, 0])

    def test_readout_translates_background_too_and_fills_only_missing_cells(self):
        d = np.array([-400, -4, 0, 4, 400])
        waves = np.random.default_rng(5).normal(size=(len(d), len(TICKS), 4))
        fill = np.arange(44, dtype=float)
        integral = np.pad(waves.cumsum(axis=1), ((0, 0), (1, 0), (0, 0)))
        actual = aligned_features(integral, d, fill)
        for row, offset in enumerate(d):
            values = []
            for j in range(11):
                shifted = j * BIN + np.arange(BIN) + offset // 4
                valid = (shifted >= 0) & (shifted < len(TICKS))
                bins = np.tile(fill[4*j:4*j+4], (BIN, 1))
                bins[valid] = waves[row, shifted[valid]]
                values.extend(bins.mean(axis=0))
            np.testing.assert_allclose(actual[row], values, atol=1e-12)

    def test_known_offset_cannot_affect_locator_or_fixed_predictions(self):
        waves = np.random.default_rng(403).normal(size=(6, len(TICKS), 4))
        raw = locator_scores(waves)
        calibration = raw.mean(axis=0), raw.std(axis=0)
        model = {k: np.zeros(44) for k in ("mean", "median", "center")}
        model.update(scale=np.ones(44), coef=np.linspace(-1, 1, 44))
        ref, times = decode(waves, model, calibration)
        trial, times_again = decode(waves, model, calibration, np.arange(6)*4)
        np.testing.assert_array_equal(times_again, times)
        for k in ref:
            np.testing.assert_array_equal(trial[k], ref[k])

    def test_native_clocks_baseline_and_observation_boundaries(self):
        rng = np.random.default_rng(9)
        times = np.arange(-200, 1300, 4)
        slow = rng.normal(size=(1, 10, len(times)))
        fast = np.repeat(slow, 2, axis=-1)
        fast[:, :, ::2] += .5
        fast[:, :, 1::2] -= .5
        base = dict(times=times, data=slow, channels=list(range(10)))
        ref = traces(base, [0])["trace"]
        fast[:, :, np.arange(-200, 1300, 2) >= 1200] = 1e8
        other = traces(dict(base, times=np.arange(-200, 1300, 2), data=fast), [0])["trace"]
        np.testing.assert_allclose(ref, other, atol=1e-12)
