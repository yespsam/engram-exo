import unittest

import numpy as np

from tools.film_recall import grid_shift
from tools.film_progress import credits, local_order, margins, matched_pairs, nuisance_scores, reference


class ProgressMatchTests(unittest.TestCase):
    def test_match_is_inclusive_at_two_points_and_does_not_reuse_windows(self):
        records = {"a": [dict(window=10, film=1, scene=4), dict(window=25, film=1, scene=4)],
                   "b": [dict(window=12, film=1, scene=5), dict(window=26, film=1, scene=5)],
                   "c": [dict(window=8, film=2, scene=6)]}
        lengths = dict.fromkeys(records, 100)
        pairs, audit = matched_pairs(records, "scene", lengths)
        # The closer a/b match consumes the single allowed unordered target pair for that dyad.
        self.assertEqual([(p[2], p[3]) for p in pairs], [(25, 26)])
        self.assertEqual(audit["before_deduplication"], 2)
        film_pairs, _ = matched_pairs(records, "film", lengths)
        self.assertEqual(len(film_pairs), 1)
        self.assertEqual(film_pairs[0][-1], .02)

    def test_local_order_counts_windows_of_the_same_film_only(self):
        rows = {"a": [dict(window=15, film=4), dict(window=12, film=1), dict(window=7, film=4)]}
        ranks = local_order(rows)
        self.assertEqual([float(ranks["a", i]) for i in (7, 12, 15)], [.25, .5, .75])

    def test_grid_shift_preserves_world_coordinates(self):
        affine = np.diag([-2., 2., 2., 1.])
        other = affine.copy()
        other[:3, 3] = [4., -12., 20.]
        shift = grid_shift(affine, other)
        for point in (np.array([1., 2., 3.]), np.array([12., 11., 7.])):
            viewing = affine @ np.r_[4 * point + 1.5, 1.]
            recalling = other @ np.r_[4 * (point + shift) + 1.5, 1.]
            np.testing.assert_allclose(viewing, recalling)
        self.assertIsNone(grid_shift(affine, affine))
        other[1, 1] = 3
        with self.assertRaises(ValueError):
            grid_shift(affine, other)

    def test_joint_assignment_can_pass_with_one_wrong_individual_choice(self):
        left, right = np.array([[1., 3.]]), np.array([[2., 8.]])
        a, b = margins(left, right, np.array([0]), np.array([1]))
        self.assertLess(a[0], 0)
        self.assertEqual(credits(a + b).tolist(), [1.])
        self.assertEqual(credits(np.array([0., -1e-12, -2e-12])).tolist(), [.5, .5, 0.])

    def test_unseen_control_target_shrinks_to_overall_mean(self):
        train = {"old": [dict(film=1, nuisance=[0., 0., 0.]), dict(film=2, nuisance=[1., 0., 0.])]}
        target = {"new": [dict(window=0, nuisance=[.5, 0., 0.])]}
        values = nuisance_scores(train, target, "film", [1, 2, 3], [0])["new", 0]
        self.assertEqual(values[2], 0.)
        self.assertEqual(values[0], values[1])

    def test_shared_permutation_moves_target_columns_for_both_windows(self):
        left, right = np.eye(5)[[0]], np.eye(5)[[1]]
        r = reference(left, right, np.array([0]), np.array([1]), np.ones(1), None, "film", 1.)
        # Compare to an explicit loop which moves the same two candidate names for both readings.
        from itertools import permutations
        n = sum(left[0, q[0]] + right[0, q[1]] > left[0, q[1]] + right[0, q[0]]
                for q in permutations(range(5)))
        self.assertEqual(r["at_least_observed"], n)
