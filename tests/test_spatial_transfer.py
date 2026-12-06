import unittest

try:
    import numpy as np
    from tools.spatial_recall import cue_features
    from tools.spatial_transfer import paired_window, trial_selection
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class SpatialTransferTests(unittest.TestCase):
    def test_choose_first_retrieval_before_screening(self):
        names = np.array(list("aabccabd"))
        conditions = np.array([1, 2, 2, 1, 2, 2, 2, 2])
        angles = np.array([45, 45, 90, 170, 170, 45, 90, 300])
        bad = np.array([0, 1, 0, 0, 0, 0, 0, 0])
        kept, audit = trial_selection(names, conditions, angles, bad, ["a", "b", "c"])
        self.assertEqual(kept.tolist(), [4])
        self.assertEqual([audit[k] for k in ("first_retrieval", "held_first", "first_artifact", "clean_on_boundary")],
                         [4, 3, 1, 1])

    def test_pairing_matches_original_features_and_uses_only_samples_in_window(self):
        rng = np.random.default_rng(10)
        times = np.arange(-800, 2252, 2)
        native = rng.normal(size=(3, 10, len(times)))
        cue = rng.normal(size=(2, 10, 200))
        baseline = rng.normal(size=(2, 2, 50))
        indices = [2, 0]
        native[np.ix_(indices, range(10), np.flatnonzero((times >= 400) & (times < 1200)))] = cue.repeat(2, axis=-1)
        native[np.ix_(indices, [8, 9], np.flatnonzero((times >= -200) & (times < 0)))] = baseline.repeat(2, axis=-1)
        actual = cue_features(paired_window(native, indices, range(10), times, 400, 1200),
                              paired_window(native, indices, [8, 9], times, -200, 0))
        for k, expected in cue_features(cue, baseline).items():
            np.testing.assert_array_equal(actual[k], expected)
        with self.assertRaises(ValueError):
            paired_window(native, indices, [0], times + 1, 400, 1200)
