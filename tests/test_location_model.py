from functools import reduce
import operator
import unittest

from tools.location_model import A, B, BOTH, DELAYS, labels_at_probes, marker_offset, repeat, run
from tools.location_model_handoff import receive


class LocationModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run()

    def test_rolling_window_matches_literal_union_including_endpoint(self):
        trace = repeat(bytes([A, A, 0, 0, B, B, BOTH]), 20000)
        for window in (1, 2, 3, 7):
            direct = bytes(reduce(operator.or_, trace[t-window+1:t+1]) for t in DELAYS)
            self.assertEqual(labels_at_probes(trace, window), direct)

    def test_short_event_is_only_detectable_during_eligible_holds(self):
        rows = self.result["brief_events"]
        for row in rows:
            expected = row["duration_ms"] if row["start_ms"] == 9000 else 0
            self.assertEqual(row["matching_onsets"], expected)
            self.assertAlmostEqual(row["detect_if_one_hold"], expected * 3 / (4 * 8001))
        middle = next(r for r in rows if r["start_ms"] == 9000 and r["duration_ms"] == 1000)
        self.assertAlmostEqual(middle["detect_if_every_hold"], 1-(7001/8001)**6)

    def test_distinct_internal_dynamics_have_identical_report_files(self):
        witness = self.result["report_equivalence"]
        self.assertEqual(witness["both_onsets"], [8001, 8001])
        self.assertTrue(witness["identical_records"] and witness["identical_scores"])
        for row in self.result["exclusive_switching"]:
            if row["window_ms"] == 1:
                self.assertEqual(row["false_both_onsets"], 0)

    def test_unknown_clock_boundary_and_external_markers(self):
        clocks = self.result["two_channel_observation"]
        self.assertEqual(clocks["reference_joint_ticks"], [100, 0])
        self.assertEqual(clocks["first_ambiguous_absolute_error_bound_ms"], 50)
        self.assertEqual(clocks["overlap_ticks_by_offset"][50], [50, 50])
        self.assertTrue(clocks["equal_unmarked_traces_joint_plus50_alternating_minus50"])
        self.assertEqual(clocks["marker_corrected_pairs_matching_reference"], clocks["offsets_checked"])
        self.assertEqual(marker_offset((151,449), (110,408)), -41)
        with self.assertRaises(ValueError):
            marker_offset((151,449), (110,409))

    def test_storage_receiver_rejects_dropped_ticks_or_a_model_label(self):
        packet = dict(tick_ms=1, a="01"*10000, b="10"*10000)
        self.assertEqual(receive("channels", packet)["joint_ms"], 0)
        with self.assertRaises(ValueError):
            receive("channels", dict(packet, a=packet["a"][1:]))
        with self.assertRaises(ValueError):
            receive("channels", dict(packet, model="alternating"))
