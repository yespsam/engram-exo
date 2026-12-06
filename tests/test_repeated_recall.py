import unittest

try:
    import numpy as np
    from tools.repeated_recall import cumulative_predictions
    from tools.spatial_iem import held_trial_groups, trial_scores
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class RepeatedRecallTests(unittest.TestCase):
    def test_shared_complete_groups_and_no_later_substitution(self):
        r = dict(names=np.tile(list("abcd"), 8), angles=np.full(32, 45.), clicks=np.full(32, 45.),
                 artifact=np.zeros(32, dtype=int))
        r["artifact"][21] = 1  # sixth b
        r["clicks"][26] = 90  # seventh c
        train, groups, audit = held_trial_groups(r, ["a"], ["b", "c", "d"], [5, 6, 7])
        self.assertEqual(train.tolist(), [0, 4, 8, 12])
        self.assertEqual(groups.tolist(), [[19, 23, 27]])
        self.assertEqual(audit["test"], dict(candidates=3, artifact=1, unknown_target=0, unknown_click=1, included=1))

    def test_combine_scores_in_order_including_ties(self):
        scores = np.array([[-3., 1., 1.], [-1., 1., .25], [.01, -.02, .10]])
        np.testing.assert_array_equal(cumulative_predictions(scores), [[0, 0, 0], [0, 1, 1], [1, 0, 1]])
        with self.assertRaises(ValueError):
            cumulative_predictions(np.array([[0., np.nan, 1.]]))

    def test_scores_are_blind_to_test_angles_and_clicks(self):
        rng = np.random.default_rng(7)
        times = np.arange(-1000, 1752, 4)
        bins = np.tile(np.arange(8), 3)
        r = dict(position_bins=bins.copy(), angles=22.5 + bins * 45, clicks=rng.uniform(0, 360, 24),
                 times=times, data=rng.normal(size=(24, 22, len(times))))
        train, test = np.arange(16), np.arange(16, 24)
        before = trial_scores(r, list(range(20)), [20, 21], train, test)
        r["position_bins"][test] = 0
        r["angles"][test] = 270.
        r["clicks"][:] = np.nan
        after = trial_scores(r, list(range(20)), [20, 21], train, test)
        np.testing.assert_array_equal(before, after)
