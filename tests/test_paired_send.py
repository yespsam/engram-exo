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

from tools.paired_memory_score import grade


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
