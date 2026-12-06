import unittest

try:
    import numpy as np
    from tools.spatial_calibration import split_trials
    from tools.spatial_encoding import encoding_features, meets_visual_target
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class SpatialEncodingTests(unittest.TestCase):
    def test_encoding_rounds_omit_interleaved_retrievals(self):
        names = np.array(list("abab") * 7)
        condition = np.tile([1, 1, 2, 2], 7)
        early, late, _ = split_trials(names, condition, ["a"], ["b"], trial_condition=1)
        self.assertEqual(early.tolist(), list(range(0, 24, 4)))
        self.assertEqual(late.tolist(), [25])

    def test_visual_to_recall_numbers_each_condition_independently(self):
        names = np.array(list("abab") * 9)
        condition = np.tile([1, 1, 2, 2], 9)
        early, late, rounds = split_trials(names, condition, ["a"], ["b"], trial_condition=1,
                                           test_condition=2, test_repetition=9)
        self.assertEqual(early.tolist(), list(range(0, 24, 4)))
        self.assertEqual(late.tolist(), [35])
        self.assertEqual(rounds[late].tolist(), [9])
        with self.assertRaises(ValueError):
            split_trials(names[:-4], condition[:-4], ["a"], ["b"], trial_condition=1,
                         test_condition=2, test_repetition=9)

    def test_visual_voltage_is_baselined_and_ends_before_cue_offset(self):
        times = np.arange(-800, 2252, 2)
        wave = np.broadcast_to(np.arange(10)[None, :, None], (1, 10, len(times))).astype(float).copy()
        for n, start in enumerate([100, 200, 300], 1):
            wave[0, 0, (times >= start) & (times < start + 100)] += n
            wave[0, 9, (times >= start) & (times < start + 100)] -= 2 * n
        wave[:, :, times >= 400] += 100 + np.sin(2 * np.pi * 10 * times[times >= 400] / 1000)
        features = encoding_features(dict(data=wave, times=times, channels=list(range(10))), [0])
        np.testing.assert_allclose(features["early_scalp"], [[1, 0, 0, 0, 2, 0, 0, 0, 3, 0, 0, 0]])
        np.testing.assert_allclose(features["early_ocular"], [[0, -2, 0, -4, 0, -6]])

    def test_visible_decision_requires_effect_size_and_both_lower_bounds(self):
        self.assertTrue(meets_visual_target(.60, .51, .001))
        self.assertFalse(meets_visual_target(.59, .51, .001))
        self.assertFalse(meets_visual_target(.65, .50, .001))
        self.assertFalse(meets_visual_target(.65, .51, 0))
