import unittest

try:
    import numpy as np
    from tools.study_direction import isolated_features
    from tools.voltage_alpha import decisions, trial_values
    from tools.direction_replication import model_vectors
    from tools.spatial_iem import RIGHT
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class VoltageAlphaTests(unittest.TestCase):
    def test_three_repeats_merge_continuous_scores_before_decoding(self):
        repeats = np.zeros((3, 20))
        repeats[:, 0] = [-1, -1, 3]
        repeats[:, 1] = [-1, 1, 0]
        repeats[:2, 4 + 2] = 1
        repeats[2, 4 + 7] = 4
        pred = decisions(repeats.mean(axis=0, keepdims=True))
        for key in ("early_scalp", "early_ocular", "direction_alpha"):
            self.assertEqual(pred[key].tolist(), [1])

    def test_voltage_and_power_use_numerically_matched_rows(self):
        rng = np.random.default_rng(92)
        times = np.arange(-800, 2252, 2)
        channels = list(range(10))
        data = rng.normal(size=(20, 10, len(times)))
        record = dict(data=data, times=times, channels=channels)
        rows = np.arange(20)
        bins = np.tile(np.arange(8), 2)
        y = np.isin(bins, RIGHT).astype(int)
        values = trial_values(record, rows, channels, 8, bins, y)
        baseline = data[:, -2:, (times >= -200) & (times < 0)].mean(-1)
        power, volts = isolated_features(data, rows, channels, times, 0, baseline)
        np.testing.assert_allclose(values[:, 4:], model_vectors(power, volts, 8, bins), atol=1e-10)
        # Changing another held-out trial cannot change the remaining predictions.
        data[-1] = rng.normal(size=data[-1].shape)
        np.testing.assert_array_equal(trial_values(record, rows, channels, 8, bins, y)[:-1], values[:-1])
