import unittest

try:
    import numpy as np
    from tools.temporal_recall import STARTS, features
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class TemporalRecallTests(unittest.TestCase):
    def test_time_order_average_controls_and_response_exclusion_at_both_rates(self):
        for step in (2, 4):
            times = np.arange(-220, 1300, step)
            wave = np.full((2, 10, len(times)), 1e6)
            wave[:, :, (times >= -200) & (times < 0)] = 3
            patterns = np.arange(11 * 10).reshape(11, 10) ** 2
            for i, start in enumerate(STARTS):
                mask = (times >= start) & (times < start + 100)
                wave[0][:, mask] = patterns[i, :, None] + 3
                wave[1][:, mask] = -patterns[i, :, None] + 3
            result = features(dict(times=times, data=wave, channels=list(range(10))), [1, 0])
            expected = patterns[:, :8:2] - patterns[:, 1:8:2]
            for key, values in (("temporal_scalp", expected.ravel()), ("mean_scalp", expected.mean(axis=0)),
                                ("early_scalp", expected[:3].ravel()), ("temporal_ocular", patterns[:, 8:].ravel())):
                np.testing.assert_allclose(result[key], np.stack([-values, values]))
