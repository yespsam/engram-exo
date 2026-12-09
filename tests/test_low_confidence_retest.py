from collections import Counter
from hashlib import sha256
import json
import unittest

from engram.low_confidence_reader import choose, decode_flags, flag_bytes
from engram.probe_reader import STATUS, allocation
from tools.low_confidence_score import channel_pass, summarize
from tools.single_gap_score import transitions


class LowConfidenceRetestTests(unittest.TestCase):
    def test_eight_reserved_then_existing_conflict_order(self):
        first = "L"*20 + "x"*100 + "-"*72
        flags = "l"*20 + "."*172
        reserved, selected = choose([STATUS[c] for c in first], flags, "100")
        rank = sorted(range(192), key=lambda i: sha256(f"retest:probe-unit-100:{i}".encode()).digest())
        self.assertEqual(reserved, sorted([i for i in rank if i < 20][:8]))
        self.assertEqual(selected, sorted(reserved + [i for i in rank if 20 <= i < 120][:56]))

    def test_shortage_and_absent_flags_return_slots(self):
        for n in (0, 1, 7):
            first = "R"*n + "x"*(192-n)
            reserved, selected = choose([STATUS[c] for c in first], "l"*n + "."*(192-n), "10")
            self.assertEqual(reserved, list(range(n)))
            self.assertEqual(len(set(selected)), 64)
            if n == 0:
                self.assertEqual(selected, allocation(first, "10", "A", None)[2])

    def test_fallback_can_include_more_than_eight_low_deliveries(self):
        reserved, chosen = choose(["delivered"]*192, "l"*192, "2")
        self.assertEqual(len(reserved), 8)
        self.assertEqual(len(chosen), 64)
        self.assertTrue(set(reserved).issubset(chosen))

    def test_inconsistent_flags_are_rejected(self):
        for state, flag in (("delivered", "."), ("retry", "l"), ("unknown", "o"), ("invalid", ".")):
            with self.assertRaises(ValueError):
                choose([state]*192, flag*192, "1")
        with self.assertRaises(ValueError):
            choose(["retry"]*192, "."*191, "1")

    def test_flag_sidecar_is_bound_and_contains_only_blind_fields(self):
        raw = flag_bytes("a"*64, "l"*192)
        self.assertEqual(decode_flags(raw, "a"*64), "l"*192)
        with self.assertRaises(ValueError):
            decode_flags(raw, "b"*64)
        with self.assertRaises(ValueError):
            decode_flags(json.dumps(dict(json.loads(raw), expected="L")).encode(), "a"*64)

    def test_paired_gross_and_net_counts(self):
        a = ["CRL", "BRL", "?LL", "CLL", "CLL"]
        b = ["?LL", "CLL", "BRL", "?LL", "CLL"]
        r = summarize(transitions(a, b, ["CLL"]*5))
        self.assertEqual((r["avoided"], r["introduced"], r["net_avoided"]), (2, 1, 1))
        self.assertEqual((r["lost"], r["gained"], r["net_lost"]), (1, 1, 0))
        self.assertTrue(channel_pass(r))

    def test_each_channel_requires_strict_error_reduction_and_no_exact_loss(self):
        self.assertFalse(channel_pass(summarize(Counter(exact_to_exact=64))))
        self.assertFalse(channel_pass(summarize(Counter(complete_wrong_to_incomplete=2, exact_to_incomplete=1))))
        self.assertTrue(channel_pass(summarize(Counter(complete_wrong_to_incomplete=2))))
