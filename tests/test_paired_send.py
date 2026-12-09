from copy import deepcopy
import unittest

try:
    import numpy as np
    from source_memory.paired_fixture import fixture
    from source_memory.paired_send import blind_predict, groups
except ModuleNotFoundError as exc:
    if exc.name not in {"numpy", "scipy"}:
        raise
    fixture = None

from tools.paired_memory_score import delivery_diagnostics, grade


class SingleSessionAgreementTests(unittest.TestCase):
    def test_constant_output_can_match_eleven_answers(self):
        reports = ["left"] + ["right"] * 11
        score = delivery_diagnostics([(r, r, "right") for r in reports])
        self.assertEqual(score["balanced_accuracy"], .5)
        self.assertEqual(score["fixed_margins_p_greater"], 1)

    def test_ten_matches_with_balanced_margins(self):
        outcomes = [("left", "left")] * 5 + [("right", "right")] * 5 + [("left", "right"), ("right", "left")]
        score = delivery_diagnostics([(None, report, decoded) for report, decoded in outcomes])
        self.assertAlmostEqual(score["fixed_margins_p_greater"], 37/924)
        self.assertEqual(score["by_reported_side"]["left"], {"hits": 5, "scored": 6})
        self.assertAlmostEqual(score["agreement_wilson95"][0], .551969, places=5)
        self.assertAlmostEqual(score["agreement_wilson95"][1], .953035, places=5)

    def test_absent_pairs_or_missing_side(self):
        empty = delivery_diagnostics([])
        self.assertIsNone(empty["agreement_wilson95"])
        self.assertIsNone(empty["fixed_margins_p_greater"])
        one_side = delivery_diagnostics([(None, "left", "left")])
        self.assertIsNone(one_side["balanced_accuracy"])
        self.assertEqual(one_side["fixed_margins_p_greater"], 1)


@unittest.skipIf(fixture is None, "requires research dependencies")
class PairedSendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log, cls.key, cls.capture = fixture()
        cls.pred = blind_predict(cls.log, {k: np.asarray(v) for k, v in cls.capture.items()})

    def test_planted_outcomes_and_missingness(self):
        result = grade(self.pred, self.key)
        self.assertEqual(result["complete"], 10)
        self.assertEqual(result["missing"], {"decoded": 1, "report": 1})
        self.assertEqual([result[k] for k in ("correct_recall_delivered", "correct_recall_misdelivered",
                         "wrong_recall_delivered", "wrong_recall_changed_to_studied")], [3, 3, 2, 2])
        self.assertEqual(result["origin"], "synthetic")
        self.assertEqual(result["study_to_report"], {"hits": 6, "scored": 11})
        self.assertEqual(result["report_to_receiver"], {"hits": 5, "scored": 10})

    def test_flipping_only_last_four_flash_responses_requests_retry(self):
        data = {k: np.asarray(v) for k, v in self.capture.items()}
        data["uv"] = data["uv"].copy()
        events, _ = groups(data["green_left"], data["green_right"])[48]
        for side in (0, 1):
            for at in [t for t, s in events if s == side][-2:]:
                data["uv"][at+45:at+75, :8] *= -1
        from engram.paired_packets import readout
        received = blind_predict(self.log, data, agreement=True)["trials"]
        self.assertEqual(received[0]["readings"], {"first": "left", "last": "right"})
        self.assertEqual(readout(received[0], "agreement"), ("unknown", "retry"))
        self.assertEqual(readout(received[-1], "agreement"), ("unknown", "unknown"))

    def test_indexed_blinding_and_clock(self):
        data = {k: np.asarray(v) for k,v in self.capture.items()}
        log = deepcopy(self.log)
        log["trials"][0]["green_left"].reverse()
        if log["trials"][0]["green_left"] == self.log["trials"][0]["green_left"]:
            log["trials"][0]["green_left"] = [1-b for b in log["trials"][0]["green_left"]]
        with self.assertRaisesRegex(ValueError, "sides"):
            blind_predict(log, data)
        with self.assertRaisesRegex(ValueError, "clock|sample"):
            blind_predict(self.log, dict(data, sample=np.roll(data["sample"], 1)))
        with self.assertRaisesRegex(ValueError, "identity"):
            blind_predict(self.log, dict(data, session=np.array("another")))
        log = deepcopy(self.log); log["trials"][0]["studied"] = "left"
        with self.assertRaisesRegex(ValueError, "fields"):
            blind_predict(log, data)

    def test_ttl_missing_flash_and_early_confirmation(self):
        left = self.capture["green_left"].copy()
        right = self.capture["green_right"].copy()
        at = np.flatnonzero(left | right)[0]
        left[at:at+63] = right[at:at+63] = 0
        with self.assertRaises(ValueError):
            groups(left, right)
        key = deepcopy(self.key)
        key["trials"][-1]["feedback_ms"] = 12
        with self.assertRaisesRegex(ValueError, "precede"):
            grade(self.pred, key)

    def test_rehearsal_and_source_isolation(self):
        b = dict(self.log, origin="behavior_only")
        r = blind_predict(b)
        self.assertTrue(all(t["decoded"] is None for t in r["trials"]))
        with self.assertRaisesRegex(ValueError, "origin"):
            grade(r, self.key)
        with self.assertRaisesRegex(ValueError, "rehearsal"):
            blind_predict(b, self.capture)
        b["status"] = "interrupted"
        with self.assertRaisesRegex(ValueError, "interrupted"):
            blind_predict(b)

    def test_control_pairing_and_legacy_predictions(self):
        score = grade(self.pred, self.key)
        for name, metrics in score["paired_controls"].items():
            self.assertEqual(metrics["scored"], 10)
            self.assertEqual(metrics["hits"] + metrics["eeg_only_correct"] - metrics["control_only_correct"], 5)
        damaged = deepcopy(self.pred)
        damaged["trials"][0]["controls"]["eye"] = None
        with self.assertRaisesRegex(ValueError, "same trials"):
            grade(damaged, self.key)
        del damaged["trials"][0]["controls"]
        with self.assertRaisesRegex(ValueError, "both controls"):
            grade(damaged, self.key)
        for row in damaged["trials"]:
            row.pop("controls", None)
        legacy = grade(damaged, self.key)
        self.assertNotIn("paired_controls", legacy)
        self.assertEqual(legacy["delivery_diagnostics"], score["delivery_diagnostics"])
