import unittest

import numpy as np

from tools.sherlock_search import hit_summary, label_blocks, paired_reference, ranking, timing_ranking


class SherlockSearchTests(unittest.TestCase):
    def test_blocks_do_not_cross_gaps_conflicts_or_changes(self):
        labels = label_blocks([(1, 5), (4, 4), (6, 7), (9, 12)], [1, 2, 3, 4], 5)
        np.testing.assert_array_equal(labels, [1, 0, 0, 0, 4])

    def test_overlapping_matlab_unsigned_scenes_are_excluded_from_training(self):
        labels = label_blocks([(1, 4), (1, 2)], np.array([3, 4], dtype=np.uint8), 2)
        np.testing.assert_array_equal(labels, [0, 3])

    def test_scene_weighting_and_rotations(self):
        rows = ranking(np.zeros((4, 50)))
        result, shifts = hit_summary(rows, np.array([1, 1, 1, 2]), np.ones(4, bool))
        self.assertEqual(result["top1"], dict(hits=3, total=4, balanced=.5))
        self.assertEqual(result["top5"]["balanced"], 1)
        self.assertEqual(shifts[0], .5)
        self.assertEqual(shifts[49], .5)

    def test_progress_never_uses_test_labels(self):
        others = np.array([1, 1, 0, 48, 48])
        base = timing_ranking({1: np.array([1, 2, 3]), 2: others}, 1)
        other = timing_ranking({1: np.array([50, 50, 1]), 2: others}, 1)
        np.testing.assert_array_equal(base, other)
        self.assertEqual((base[0, 0], base[-1, 0]), (1, 48))
        self.assertEqual(paired_reference([.25, 0, .5]), (2, 8))
