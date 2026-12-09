import unittest
from unittest.mock import patch

from engram.probe_reader import (IDS, PROBES, SCHEDULE, allocation, bound_session, detect,
                                 ordered_probes, read)
from tools.probe_score import gate, verify_arm


def bank(session, ids, codes, pin):
    events = []
    for trial, code in zip(ids, codes):
        event = dict(trial_id=trial, subject_id="synthetic", source="synthetic_fixture", session_id=session,
                     delivery_status={"L": "delivered", "R": "delivered", "-": "unknown", "x": "retry"}[code])
        if code in "LR":
            event["action"] = {"L": "left", "R": "right"}[code]
        events.append(event)
    return dict(events=events, other_source_packets={}, archive_sha256=pin)


class ProbeTests(unittest.TestCase):
    def test_direction_requires_two_net_errors_and_four_deliveries(self):
        self.assertIsNone(detect(SCHEDULE))
        self.assertIsNone(detect("RxxR-x-x"))
        self.assertIsNone(detect("RRRLRLLR"))
        self.assertEqual(detect("RRRR----"), "right")
        self.assertEqual(detect("LLLL----"), "left")
        self.assertIsNone(detect("RLLRLRRL"))  # balanced errors cancel
        with self.assertRaises(ValueError):
            detect("RR")

    def test_originals_and_paid_retests_have_equal_total_cost(self):
        first = "xL-R" * 48
        _, _, a = allocation(first, "17", "A", None)
        _, _, f = allocation(first, "17", "F", "RRRR----")
        self.assertEqual(allocation(first, "17", "P", SCHEDULE), (None, False, f))
        _, rev, p = allocation(first, "17", "P", "RRRR----")
        self.assertTrue(rev)
        self.assertTrue(set(f) <= set(a))
        self.assertEqual([len(set(s)) + k + 192 for s,k in ((a,0), (f,8), (p,8))], [256]*3)
        for arm, evidence in (("A", SCHEDULE), ("P", None)):
            with self.assertRaises(ValueError):
                allocation(first, "17", arm, evidence)

    def test_verified_probe_bank_drives_decode_and_cannot_be_swapped(self):
        session = "u17-abcdef012345"
        first = "L" * 192
        probe_reads = "RRRR----"
        _, _, chosen = allocation(first, "17", "P", probe_reads)
        banks = {"first": bank(session, IDS, first, "1"*64),
                 "probes": bank(session+"-probe", PROBES, probe_reads, "2"*64),
                 "second": bank(bound_session(session, "P", "1"*64, "2"*64), [IDS[i] for i in chosen],
                                "R"*56, "3"*64)}
        with patch("engram.probe_reader.consume", side_effect=banks.__getitem__):
            result = read("P", "first", "second", "probes")
            self.assertEqual(result["answers"], ["CLL"]*64)
            self.assertEqual(verify_arm(result, "P", 17), 256)
            result["answers"][0] = "BRR"
            with self.assertRaisesRegex(ValueError, "cold answers"):
                verify_arm(result, "P", 17)
            banks["probes"]["archive_sha256"] = "4"*64
            with self.assertRaisesRegex(ValueError, "does not bind"):
                read("P", "first", "second", "probes")

    def test_missing_duplicate_or_unrelated_probe_cannot_vote(self):
        probes = bank("unit-probe", PROBES, "xx--RRLL", "1"*64)
        probes["events"].reverse()
        self.assertEqual(ordered_probes(probes, "unit"), "xx--RRLL")
        with self.assertRaisesRegex(ValueError, "session"):
            ordered_probes(probes, "another")
        event = probes["events"].pop()
        with self.assertRaisesRegex(ValueError, "missing"):
            ordered_probes(probes, "unit")
        probes["events"].extend([event, event])
        with self.assertRaisesRegex(ValueError, "trial"):
            ordered_probes(probes, "unit")

    def test_exact_episode_gate_checks_cost_as_well_as_switching(self):
        def arm(exact, wrong):
            return {"old_to_new": {"episodes": dict(exact=exact, complete_wrong=wrong)}}
        totals = dict(bias=dict(A=arm(50, 100), P=arm(82, 100)), baseline=dict(A=arm(160, 50), P=arm(160, 50)))
        detection = dict(false_triggers=1, correct_direction=6)
        self.assertTrue(all(gate(totals, detection, 8).values()))
        totals["baseline"]["P"] = arm(159, 50)
        self.assertFalse(gate(totals, detection, 8)["baseline_exact_preserved"])
        detection.update(false_triggers=2, correct_direction=5)
        self.assertFalse(gate(totals, detection, 8)["baseline_false_triggers_bounded"])
        self.assertFalse(gate(totals, detection, 8)["bias_direction_detected"])
