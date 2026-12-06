import unittest

try:
    import numpy as np
    from tools.signal_injection import inject, lowest_sustained, shuffled_sides
    from tools.temporal_recall import features
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class InjectionTests(unittest.TestCase):
    def test_both_native_rates_match_opposite_signed_channel_pulses(self):
        for step in (2, 4):
            times = np.arange(-200, 1200, step)
            data = np.random.default_rng(5).normal(size=(2, 10, len(times)))
            record = dict(data=data, times=times, channels=list(range(10)))
            clean = features(record, [0, 1])
            original = data.copy()
            changed = data.copy()
            pulse = np.zeros(len(times))
            pulse[(times >= 500) & (times < 800)] = .5
            pulse[(times >= 600) & (times < 700)] = 1.
            for row, sign in enumerate((-1, 1)):
                changed[row, :8:2] += sign * 3.0 * pulse / 2
                changed[row, 1:8:2] -= sign * 3.0 * pulse / 2
            physical = features(dict(record, data=changed), [0, 1])
            added = inject(clean["temporal_scalp"], np.array([0, 1]), 3.)
            np.testing.assert_allclose(added, physical["temporal_scalp"], atol=1e-12)
            np.testing.assert_array_equal(physical["temporal_ocular"], clean["temporal_ocular"])
            np.testing.assert_array_equal(data, original)

    def test_threshold_requires_all_stronger_levels_and_handles_no_pass(self):
        grid = (0, .5, 1., 2., 4.)
        self.assertEqual(lowest_sustained(grid, [False, True, False, True, True]),
                         dict(lowest_passing_uv=2., next_weaker_uv=1.))
        self.assertEqual(lowest_sustained(grid, [False, True, True, True, False]),
                         dict(lowest_passing_uv=None, next_weaker_uv=None))

    def test_sham_preserves_each_persons_counts_and_seed(self):
        ids = np.repeat([3, 7], 24)
        sides = np.tile([0, 0, 1], 16)
        shuffled = shuffled_sides(sides, ids)
        np.testing.assert_array_equal(shuffled, shuffled_sides(sides, ids))
        for p in (3, 7):
            self.assertCountEqual(shuffled[ids == p].tolist(), sides[ids == p].tolist())
        self.assertTrue(np.any(shuffled != sides))
