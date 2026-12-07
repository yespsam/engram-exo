import unittest

from tools.location_probe import score
from tools.location_probe_check import fixture


class LocationProbeTests(unittest.TestCase):
    def test_same_retrospective_distinct_online_reports(self):
        for first in ("A", "B"):
            for sampled_first in (False, True):
                for key, category in (("view","current_view"), ("both","both"), (None,"missed")):
                    with self.subTest(first=first, sampled_first=sampled_first, key=key):
                        result = score(fixture([key]*6, sampled_first, first))
                        self.assertEqual(result["sampled"]["recall"], "simultaneous")
                        self.assertEqual(result["probe_free"]["probes"], 0)
                        for counts in result["sampled"]["by_view"].values():
                            self.assertEqual(sum(counts.values()), 3)
                            self.assertEqual(counts[category], 3)

    def test_other_unknown_opposite_and_timeout_have_separate_counts(self):
        data = fixture(["other",None,"unsure","opposite","both","view"])
        sampled = score(data)["sampled"]
        counts = sampled["by_view"]
        self.assertTrue(all(sum(side[key] for side in counts.values()) == 1 for key in counts["A"]))
        missed = sampled["observations"][1]
        self.assertEqual(missed, dict(phase=3, view="A", report=None, ms_since_view=6810, response_ms=None))

    def test_invalid_times_and_unmatched_views(self):
        for change in ("late","duplicate_view","missing_probe","invalid_gap","early_recall","partial"):
            with self.subTest(change=change):
                log = fixture(["view"]*6)
                block = log["blocks"][0]
                phase = block["phases"][0]
                if change == "late":
                    phase["probe"]["closed_ms"] = phase["probe"]["answer_ms"] = phase["probe"]["shown_ms"]+5001
                elif change == "duplicate_view":
                    log["blocks"][1]["phases"][1]["view"] = phase["view"]
                elif change == "missing_probe":
                    phase["probe"] = None
                elif change == "invalid_gap":
                    phase["max_gap_ms"] = 501
                elif change == "early_recall":
                    block["recall_ms"] = phase["end_ms"]
                elif change == "partial":
                    log["status"] = "running"
                with self.assertRaises(ValueError):
                    score(log)

    def test_interrupted_session_has_no_counts(self):
        log = fixture(["view"]*6)
        log.update(status="interrupted", reason="focus lost")
        self.assertNotIn("sampled", score(log))
