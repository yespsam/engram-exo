import unittest
from collections import Counter

try:
    import numpy as np
    from tools.spatial_calibration import matched_rows, split_trials
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class SpatialCalibrationTests(unittest.TestCase):
    def test_split_ignores_encoding_and_keeps_time_and_items_disjoint(self):
        names = np.array(list("ab") * 8)
        conditions = np.array([1, 1] + [2] * 14)
        early, late, rounds = split_trials(names, conditions, ["a"], ["b"])
        self.assertEqual(early.tolist(), [2, 4, 6, 8, 10, 12])
        self.assertEqual(late.tolist(), [15])
        self.assertEqual(rounds[late].tolist(), [7])
        with self.assertRaises(ValueError):
            split_trials(names, conditions, ["a"], ["a"])
        with self.assertRaises(ValueError):
            split_trials(np.array(list("b" * 7 + "a" * 6)), np.full(13, 2), ["a"], ["b"])

    def test_matched_donors_preserve_quotas_exclude_self_and_ignore_row_order(self):
        person = np.repeat([1, 2, 3], 6)
        item = np.tile(list("abcabc"), 3)
        rounds = np.tile([1, 1, 1, 2, 2, 2], 3)
        y = np.array([0, 0, 1, 0, 0, 1, 1, 0, 1, 1, 0, 1, 0, 1, 0, 0, 1, 0])
        idx = matched_rows(1, person, item, rounds, y)
        self.assertEqual(len(idx), len(set(idx)))
        self.assertTrue(np.all(person[idx] != 1))
        self.assertEqual(Counter(zip(rounds[idx], y[idx])), Counter(zip(rounds[:6], y[:6])))
        perm = np.random.default_rng(6).permutation(len(y))
        again = matched_rows(1, person[perm], item[perm], rounds[perm], y[perm])
        self.assertEqual(idx.tolist(), perm[again].tolist())
        with self.assertRaises(ValueError):
            matched_rows(1, person[:6], item[:6], rounds[:6], y[:6])
