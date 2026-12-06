import unittest

try:
    import numpy as np
    from tools.early_recall import recall_trials
    from tools.recognition import apply_ridge, fit_ridge, predict
    from tools.spatial_encoding import early_features
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class EarlyRecallTests(unittest.TestCase):
    def test_original_predict_and_saved_model_have_the_same_outputs(self):
        x = np.array([[0., 1.], [1., 1.], [2., 1.], [3., 1.]])
        y = np.array([0, 0, 1, 1])
        test = np.array([[np.nan, 1.], [4., 3.], [-1., 0.]])
        model = {k: v.tolist() for k, v in fit_ridge(x, y).items()}
        np.testing.assert_array_equal(apply_ridge(model, test), predict(x, y, test))
        np.testing.assert_array_equal(apply_ridge(model, test)[1:], [1, 0])

    def test_physical_windows_agree_at_native_and_double_rate(self):
        times = np.arange(-800, 504, 4)
        wave = np.random.default_rng(10).normal(size=(3, 10, len(times)))
        rec = dict(times=times, channels=list(range(10)), data=wave)
        doubled = dict(times=np.arange(times[0], times[-1] + 4, 2), channels=rec["channels"],
                       data=np.repeat(wave, 2, axis=-1))
        for k, values in early_features(rec, [2, 0]).items():
            np.testing.assert_allclose(early_features(doubled, [2, 0])[k], values)

    def test_fifth_recall_selected_before_artifact_and_click_filters(self):
        names = np.tile(list("abcd"), 7)
        condition = np.array([1] * 4 + [2] * 24)
        artifact = np.zeros(len(names), dtype=int)
        artifact[20] = 1
        angles = np.tile([10., 270., 180., 0.], 7)
        clicks = angles.copy()
        clicks[22] = 90
        times = np.arange(-800, 404, 4)
        r = dict(names=names, condition=condition, angles=angles, clicks=clicks, artifact=artifact,
                 times=times, data=np.ones((len(names), 10, len(times))), channels=list(range(10)))
        trial, audit = recall_trials(r, list("abcd"), [5], require_click=True)
        self.assertEqual(trial["source_index"].tolist(), [23])
        self.assertEqual(audit, dict(candidates=4, artifact=1, unknown_target=1, unknown_click=1, included=1))
        trial, _ = recall_trials(r, list("abcd"), [5], require_click=False)
        self.assertEqual(trial["source_index"].tolist(), [22, 23])
