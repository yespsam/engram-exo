import unittest

from tools.paired_memory_score import grade

try:
    import numpy as np
    from tools.active_send import features
except ModuleNotFoundError as exc:
    if exc.name not in {"numpy", "scipy"}:
        raise
    features = None


class PairedReportTests(unittest.TestCase):
    def test_wrong_recall_can_be_transmitted_faithfully(self):
        key = dict(session="test", trials=[dict(trial="A", studied="right", report="left",
                   send_end_ms=500, report_ms=800, feedback_ms=None)])
        pred = dict(session="test", trials=[dict(trial="A", decoded="left")])
        self.assertEqual(grade(pred, key)["wrong_recall_delivered"], 1)
        key["trials"][0]["feedback_ms"] = 550
        with self.assertRaisesRegex(ValueError, "precede"):
            grade(pred, key)

    def test_missing_output_is_retained_and_foreign_trials_rejected(self):
        key = dict(session="test", trials=[dict(trial="A", studied="left", report="left")])
        pred = dict(session="test", trials=[dict(trial="A", decoded=None)])
        self.assertEqual(grade(pred, key)["missing"], {"decoded": 1})
        pred["trials"][0]["trial"] = "B"
        with self.assertRaisesRegex(ValueError, "planned"):
            grade(pred, key)


@unittest.skipIf(features is None, "requires research dependencies")
class ActiveSignalTests(unittest.TestCase):
    def test_unsigned_falling_edges_are_ignored_and_feedback_window_is_checked(self):
        stim = np.zeros((2, 3000), dtype=np.uint8)
        volts = np.zeros((4, 3000))
        for i in range(10):
            at = 150 + 250 * i
            stim[i % 2, at:at+60] = 1
            volts[:, at+30:at+45] = (-1)**i
        eyes = np.zeros((2, 3000))
        v = features(volts, eyes, stim, 2800)
        np.testing.assert_allclose(v["eeg"][:4], 1)
        np.testing.assert_allclose(v["pre"], 0)
        np.testing.assert_allclose(v["eye"], 0)
        with self.assertRaisesRegex(ValueError, "pre-feedback"):
            features(volts, eyes, stim, 2405)
