import unittest
from unittest.mock import patch

try:
    import numpy as np
    from tools.late_voltage import STARTS, balanced_draws, predict_person
    from tools.recognition_objects import crossed_interval
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class LateVoltageTests(unittest.TestCase):
    def test_frozen_model_uses_shifted_bins_and_the_same_pre_cue_baseline(self):
        times = np.arange(-800, 2252, 2)
        data = np.zeros((6, 10, len(times)))
        data[:, 0, (times >= -200) & (times < 0)] = 3.
        for start in STARTS:
            for j in range(3):
                t = start + 100*j
                data[:, 0, (times >= t) & (times < t + 100)] = t
        data[:, :, times >= 1600] = 1e6
        record = dict(data=data, channels=list(range(10)), times=times)
        groups = {"study": (None, np.array([[0, 1, 2]]), None), "recall": (None, np.array([[3, 4, 5]]), None)}
        def frozen(size):
            return dict(median=np.zeros(size), mean=np.full(size, 2.), scale=np.full(size, 2.),
                        center=np.ones(size), coef=np.zeros(size))
        head, eye = frozen(12), frozen(6)
        head["coef"][[0, 4, 8]] = [1, -2, 3]
        with patch("tools.late_voltage.session", return_value=(record, ["a"]*6, groups, None, None)):
            out = predict_person(((7, None, None, None, None), dict(early_scalp=head, early_ocular=eye)))
        expected = []
        for start in STARTS:
            features = (start + np.arange(3)*100 - 3 - 2)/2 - 1
            expected.extend([np.dot(features, [1, -2, 3]), 0.])
        for row in out:
            np.testing.assert_array_equal(row[4:], expected)

    def test_shared_crossed_draws_match_scalar_reference_for_paired_change(self):
        ids = np.array([1, 1, 1, 2, 2, 2, 3])
        items = np.array(["a", "b", "c", "a", "b", "c", "a"])
        y = np.array([0, 1, 0, 1, 0, 1, 0])
        pred = np.column_stack([y.copy(), 1-y])
        pred[0, 0] = 1
        catalog = ["a", "b", "c"]
        draws = balanced_draws(y, pred, ids, items, catalog, 1000)
        single = crossed_interval(y, pred[:, 0], ids, items, dict.fromkeys(catalog, "ring"), catalog,
                                  draws=1000, baseline_predictions=pred[:, 1])
        self.assertEqual(len(draws), single["usable_draws"])
        np.testing.assert_allclose(np.quantile(draws[:, 0] - draws[:, 1], [.025, .975]), single["percentile_95"])
