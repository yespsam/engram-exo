import unittest

from tools.paired_memory_score import grade

try:
    import numpy as np
    from tools.active_send import export_packets, features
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
    def test_asend_export_preserves_labels_and_rejects_scoring_keys(self):
        ledger = {"trials": [49, 51], "predictions": {"eeg": [0, 1], "eye": [1, 1], "pre": [0, 0]}}

        def convert(data):
            return list(export_packets(data, "P02", "archive-P02", "2026-12-09T00:00:00Z"))

        rows = convert(ledger)
        self.assertEqual([(p["trial_id"], p["source"], p["intent_label"]) for p in rows], [
            ("49", "active_send_eeg", "no"), ("49", "eog_control", "yes"), ("49", "prestim_control", "no"),
            ("51", "active_send_eeg", "yes"), ("51", "eog_control", "yes"), ("51", "prestim_control", "no")])
        self.assertTrue(all(p["confidence"] is None for p in rows))
        self.assertEqual([r["window_ms"]["start"] for r in rows[:3]], [120, 120, -200])
        for bad in (dict(ledger, studied=[]), dict(ledger, trials=[49, 49]), dict(ledger, trials=[1, 2]),
                    dict(ledger, predictions=dict(ledger["predictions"], key=[0, 1])),
                    dict(ledger, predictions=dict(ledger["predictions"], eye=[0])),
                    dict(ledger, predictions=dict(ledger["predictions"], pre=[1, True]))):
            with self.assertRaises(ValueError):
                convert(bad)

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
