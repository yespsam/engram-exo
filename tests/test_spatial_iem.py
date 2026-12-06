import unittest

try:
    import numpy as np
    from tools.spatial_iem import BASIS, alpha_filter, folded_slope, held_trials, total_power, tuning_curve
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class AlphaIEMTests(unittest.TestCase):
    def test_type_two_filter_matches_direct_least_squares_quadrature(self):
        taps = alpha_filter()
        nodes, weights = np.polynomial.legendre.leggauss(128)
        design, target = [], []
        for low, high, amplitude in ((0, 6.8, 0), (8, 12, 1), (13.8, 125, 0)):
            frequency = low + (nodes + 1) * (high - low) / 2
            root_weight = np.sqrt(weights * (high - low) / 2)
            design.append(2 * np.cos(np.pi / 125 * np.outer(frequency, np.arange(47) + .5)) * root_weight[:, None])
            target.append(amplitude * root_weight)
        coef = np.linalg.lstsq(np.vstack(design), np.concatenate(target), rcond=None)[0]
        np.testing.assert_allclose(taps, np.r_[coef[::-1], coef], atol=1e-11)

    def test_clean_simulated_channels_recover_center_and_slope(self):
        bins = np.tile(np.arange(8), 6)
        forward = np.random.default_rng(4).uniform(.1, 1, size=(8, 20))
        power = np.repeat(np.einsum("bc,ce->be", BASIS, forward)[bins, :, None], 3, axis=-1)
        curve, n = tuning_curve(power, bins, 519)
        np.testing.assert_allclose(curve, np.roll(BASIS[0], 4), atol=1e-12)
        self.assertEqual(n, 2)
        self.assertGreater(folded_slope(curve), 0)

    def test_single_trial_filter_cannot_use_later_voltage(self):
        rng = np.random.default_rng(10)
        times = np.arange(-1000, 1752, 4)
        r = dict(times=times, data=rng.normal(size=(3, 2, len(times))))
        before = total_power(r, np.array([0, 2]), [1], pre_response=True)
        r["data"][:, :, times >= 1250] = 1e6
        np.testing.assert_array_equal(total_power(r, np.array([0, 2]), [1], pre_response=True), before)

    def test_sixth_test_trial_is_never_replaced(self):
        r = dict(names=np.tile(list("abc"), 7), artifact=np.zeros(21), angles=np.full(21, 10.), clicks=np.full(21, 10.))
        r["artifact"][16] = 1
        train, test, audit = held_trials(r, ["a"], ["b", "c"])
        self.assertEqual(train.tolist(), [0, 3, 6, 9])
        self.assertEqual(test.tolist(), [17])
        self.assertEqual(audit["test"]["artifact"], 1)
