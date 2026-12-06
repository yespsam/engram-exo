import unittest

try:
    import numpy as np
    from tools.spatial_practice import behavior_transitions, paired_scores, select_pairs
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class SpatialPracticeTests(unittest.TestCase):
    def test_late_bad_trial_is_not_replaced_and_both_clicks_must_be_valid(self):
        names = np.array(list("abcde") * 10)
        condition = np.full(len(names), 2)
        condition[:5] = 1  # encoding, followed by nine retrievals per item
        condition[-12::5] = 1  # item d has only six retrievals
        angles = np.full(len(names), 180.)
        angles[names == "e"] = 90
        clicks = np.zeros(len(names))
        clicks[7] = np.nan  # c's first recall
        bad = np.zeros(len(names), dtype=int)
        bad[41] = 1  # b's eighth recall
        keep, counts = select_pairs(names, condition, angles, clicks, bad, list("abcde"))
        self.assertEqual(keep.tolist(), [[5, 40]])
        self.assertEqual(counts, dict(candidates=5, missing_repetitions=1, artifact_either=1,
                                      true_side_unknown=1, click_side_unknown=1, included=1))

    def test_opposite_changes_and_transition_counts(self):
        y = np.array([0, 1, 0, 1])
        clicks = np.column_stack([1 - y, y])
        scalp = clicks[:, ::-1]
        out = paired_scores(y, dict(click=clicks, posterior_alpha=scalp), np.array([1, 1, 2, 2]),
                            np.array(list("abba")), ["a", "b"])
        self.assertEqual(out["click"]["paired_interval"]["percentile_95"], [1., 1.])
        self.assertEqual(out["posterior_alpha"]["paired_interval"]["percentile_95"], [-1., -1.])
        self.assertEqual(behavior_transitions(y, clicks, scalp)["wrong_to_correct"],
                         dict(pairs=4, first_scalp_correct=4, eighth_scalp_correct=0))
