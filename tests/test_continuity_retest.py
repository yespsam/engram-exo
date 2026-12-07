import unittest

try:
    import numpy as np
    from tools.continuity_retest import LENGTH, features, grade, similarities
except ModuleNotFoundError as exc:
    if exc.name not in ('numpy','scipy'):
        raise
    np = None


@unittest.skipIf(np is None, 'requires research dependencies')
class ContinuityRetestTests(unittest.TestCase):
    def test_window_threshold_and_channel_quality(self):
        rng = np.random.default_rng(5)
        data = rng.normal(size=(15,LENGTH,8)).astype('<f4')
        data[:9] = 0
        args = (8, list(range(8)), np.ones(8))
        n, result = features(data.tobytes(), *args)
        self.assertEqual(n, 6)
        self.assertEqual(result.shape, (48,))
        data[9,100,3] = np.nan
        self.assertEqual(features(data.tobytes(), *args), (5, None))

    def test_matching_is_independent_per_probe_and_preserves_ties(self):
        x = np.array([[2.,0.], [2.,0.], [2.,3.]])
        weights = similarities(x, [x[0],x[0],x[2]])
        np.testing.assert_equal(weights, [[.5,.5,0], [.5,.5,0], [0,0,1]])
        result = grade(weights, np.array([1,0,2]))
        self.assertEqual(result['correct'], 2.)
        self.assertEqual(result['chance'], 1/3)
        np.testing.assert_equal(similarities(x, [[2.,0.],[1e8,1e8]])[0], weights[0])
