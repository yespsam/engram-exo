import unittest

import numpy as np

from tools.recall_update import counts, update_requests, weighted_scores


class RecallUpdateTests(unittest.TestCase):
    def test_toggle_can_recover_report_when_both_absolute_calls_are_wrong(self):
        first = np.array([0, 1, 0, 1])
        second = np.array([1, 0, 0, 1])
        calls = np.array([[1, 0], [0, 0], [0, 1], [0, 0]])
        changed = update_requests(calls)
        self.assertEqual((first ^ changed).tolist(), [1, 1, 1, 1])
        table = counts(first != second, changed)
        for name in ("correct_update", "false_update", "missed_update", "correct_keep"):
            self.assertEqual(table[name], 1)
        with self.assertRaises(ValueError):
            update_requests([[0, -1]])

    def test_four_cell_score_and_frequency_gain_use_different_weights(self):
        cells = np.array([0, 0, 1, 2, 3])
        # Always request a change. Two of five final bits match and three would match by retaining.
        correct = np.tile((cells % 2)[:, None], (1, 3))
        gains = np.array([-1, -1, 1, -1, 1])
        weights = np.array([[1, 1, 1, 1, 1], [1, 1, 1, 0, 1]])
        self.assertEqual(weighted_scores(weights, cells, correct, gains).tolist(), [[.5, .5, .5, -.2]])
        self.assertIsNone(counts(np.array([True]), np.array([False]))["update_precision"])
