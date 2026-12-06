import unittest

try:
    import numpy as np
    from tools.jitter_training import fit_shifted, hit_totals
    from tools.pulse_jitter import AMPLITUDE, OFFSETS, WIDTHS
    from tools.recognition import fit_ridge
    from tools.signal_injection import inject
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class JitterTrainingTests(unittest.TestCase):
    def test_extra_identical_views_preserve_original_regularization_and_scores(self):
        x = np.random.default_rng(52).normal(size=(18, 44))
        y = np.r_[np.ones(7, dtype=int), np.zeros(11, dtype=int)]
        original = fit_ridge(inject(x, y, AMPLITUDE), y)
        copies = fit_shifted(x, y, [0] * 7)
        for key in original:
            np.testing.assert_allclose(original[key], copies[key], atol=2e-12)

    def test_same_trial_offset_counts_preserve_signed_gain(self):
        y = np.array([1, 0])
        original = np.ones((2, len(OFFSETS)), dtype=int)
        modified = original.copy()
        modified[:, np.abs(OFFSETS) <= 40] = 0
        gain = hit_totals(y, modified) - hit_totals(y, original)
        expected = np.array([min(width, 40) // 4 * 2 + 1 for width in WIDTHS])
        np.testing.assert_array_equal(gain, [-expected, expected])
