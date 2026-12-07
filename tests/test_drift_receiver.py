import itertools
import unittest

from tools.drift_receiver import HIGH_STEP_US, LOW_STEP_US, SCHEMA, receive, reference_windows
from tools.location_drift import SHORT_START, capture, drop_slots, packet


class DriftReceiverTests(unittest.TestCase):
    def test_bounds_cover_every_admissible_short_clock_and_missing_bit(self):
        markers = [[0, 995], [3, 3995]]
        base = dict(schema=SCHEMA, a="10?10", b="1?1", markers=markers)
        result = receive(base)
        # Independently enumerate every integer-us rate path satisfying the end marker.
        paths = []
        rates = range(LOW_STEP_US, HIGH_STEP_US+1)
        for d1, d2 in itertools.product(rates, repeat=2):
            if 3000-d1-d2 in rates:
                paths.append((995//1000, (995+d1)//1000, (995+d1+d2)//1000))
        windows = list(reference_windows(markers, 3))
        for column, (lo, hi, _) in enumerate(windows):
            cells = {indices[column] for indices in paths}
            self.assertEqual(cells, set(range(lo, hi+1)))
        truths = set()
        for abit, bbit in itertools.product("01", repeat=2):
            a, b = base["a"].replace("?", abit), base["b"].replace("?", bbit)
            for indices in paths:
                truths.add(sum(a[c] == bit == "1" for c, bit in zip(indices, b)))
        self.assertLessEqual(result["lower"], min(truths))
        self.assertGreaterEqual(result["upper"], max(truths))
        self.assertEqual((result["missing_a"], result["missing_b"]), (1, 1))

    def test_unbracketed_ticks_and_missing_are_not_silent_zeros(self):
        p = dict(schema=SCHEMA, a="101", b="111", markers=[[1, 1000]])
        result = receive(p)
        self.assertEqual((result["lower"], result["upper"], result["unbracketed_b_ticks"]), (0, 2, 2))
        p.update(markers=[], b="000")
        self.assertEqual(receive(p)["verdict"], "overlap_excluded_on_b_ticks")
        p.update(b="???")
        self.assertEqual(receive(p)["verdict"], "insufficient_evidence")
        self.assertEqual(receive(p)["ruled_out"], [])

    def test_label_leak_and_bad_anchors_are_rejected(self):
        p = dict(schema=SCHEMA, a="101", b="010", markers=[])
        for anchors in ([[1, 0],[0, 1000]], [[0, 0],[1, 1011]], [[0, True]], [[1, 3000]]):
            with self.subTest(anchors=anchors), self.assertRaises(ValueError):
                receive(dict(p, markers=anchors))
        with self.assertRaises(ValueError):
            receive(dict(p, truth=0))

    def test_two_exact_end_markers_allow_apparent_overlap_in_alternating_source(self):
        times, a, b, truth = capture("fast_then_slow", "complement")
        self.assertEqual(truth, 0)
        endpoints = receive(packet(times, a, b, 20000))
        self.assertGreater(endpoints["nominal_both"], 0)
        self.assertEqual(endpoints["verdict"], "insufficient_evidence")
        frequent = receive(packet(times, a, b, 5000))
        self.assertEqual((frequent["lower"], frequent["upper"]), (0, 0))

    def test_same_bytes_hide_different_short_event_truths(self):
        packets = []
        for model, true_ticks in (("complement", 0), ("one_joint_cycle", 100)):
            times, a, b, truth = capture("shared", model)
            self.assertEqual(truth, true_ticks)
            packets.append(packet(times, a, drop_slots(b, range(SHORT_START, SHORT_START+200)), 100))
        self.assertEqual(*packets)
        result = receive(packets[0])
        self.assertEqual((result["lower"], result["upper"]), (0, 100))
        self.assertEqual(result["verdict"], "insufficient_evidence")
