import unittest

import numpy as np

from tools.recall_reversal import balanced, first_two, rank


class ReversalTests(unittest.TestCase):
    def test_select_before_artifact_exclusion_and_ignore_study_trials(self):
        record = dict(names=np.array(list("AAABABB")), condition=np.array([1, 2, 2, 1, 2, 2, 2]),
                      artifact=np.array([0, 1, 0, 0, 0, 0, 0]), angles=np.full(7, 45.0))
        pairs, audit = first_two(record, ["A", "B", "C"])
        self.assertEqual(pairs.tolist(), [[5, 6]])
        self.assertEqual(audit["artifact"], 1)
        self.assertEqual(audit["missing_visit"], 1)

    def test_relative_score_does_not_require_crossing_zero(self):
        self.assertEqual(rank([2, 3, -2, -4, 1, 1]).tolist(), [1, -1, 0])
        with self.assertRaises(ValueError):
            rank([0, np.nan])

    def test_order_only_is_chance_when_four_cells_are_balanced(self):
        cells = np.array([0, 1, 1, 1, 2, 3])
        credit = (cells % 2)[:, None]
        weights = np.array([[1, 1, 1, 1, 1, 1], [2, 2, 2, 2, 0, 3]])
        result = balanced(credit, cells, weights)
        self.assertEqual(result.tolist(), [[.5]])
