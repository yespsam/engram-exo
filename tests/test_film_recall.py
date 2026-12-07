import unittest

import numpy as np

from tools.film_recall import correlations
from tools.film_recall_score import equal_film, neighbors, speech_features, window_labels


class FilmRecallTests(unittest.TestCase):
    def test_annotation_majority_and_mixed_scenes(self):
        first = (0, 6, {1}, {6})
        self.assertEqual(window_labels([first], 0), (1, 6))
        self.assertEqual(window_labels([first, (6, 9, {1}, {7})], 0), (1, 0))
        self.assertEqual(window_labels([first, (6, 9, {2}, {9})], 0), (0, 0))
        self.assertEqual(window_labels([(0, 9, {1}, {5, 6})], 0), (1, 0))
        self.assertEqual(window_labels([(0, 4.5, {1}, {6})], 0), (0, 0))

    def test_spoken_overlap_is_counted_once_and_rate_uses_window(self):
        self.assertEqual(speech_features([(0, 6, 6), (3, 9, 3)], 0), (1., 1.))

    def test_film_weighting_and_correlation(self):
        self.assertEqual(equal_film(np.array([[1, 0], [9, 0]])), .5)
        vectors = np.array([[1, 0, -1], [-2, 0, 2]])
        np.testing.assert_allclose(correlations(vectors, vectors), [[1, -1], [-1, 1]])
        with self.assertRaises(ValueError):
            correlations(np.ones((1, 3)), vectors)
        self.assertEqual(neighbors(np.zeros((10, 1)), np.array([3]*4 + [2]*4 + [1, 3]),
                                   np.zeros((1, 1))), [2])
