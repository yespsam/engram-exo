import unittest

from engram.probe_reader import SINGLE_GAP, allocation, compact_answers, sole_gaps
from tools.single_gap_design import ARMS, CONDITIONS
from tools.single_gap_score import gates, transitions, verify_pair


class SingleGapTests(unittest.TestCase):
    def test_conflict_and_missing_in_almost_complete_episodes_take_priority(self):
        first = "LR-LRx" + "xxx" * 62
        selected = allocation(first, "unit", SINGLE_GAP, None)[2]
        self.assertEqual(sole_gaps(first), {2, 5})
        self.assertTrue({2, 5}.issubset(selected))
        self.assertEqual(len(set(selected)), 64)
        self.assertEqual(selected, sorted(selected))
        self.assertNotIn(2, allocation(first, "unit", "A", None)[2])
        self.assertEqual(selected, allocation(first.translate(str.maketrans("LR", "RL")),
                                              "unit", SINGLE_GAP, None)[2])

    def test_no_single_gap_uses_legacy_order(self):
        for first in ("LRL" * 64, "Lx-" * 64, "xxx" * 64):
            self.assertEqual(allocation(first, "unit", "A", None), allocation(first, "unit", SINGLE_GAP, None))
        with self.assertRaises(ValueError):
            allocation("LR?" * 64, "unit", SINGLE_GAP, None)
        with self.assertRaises(ValueError):
            allocation("LRx" * 64, "unit", SINGLE_GAP, "LRRLRLLR")

    def test_all_single_gaps_fit_and_each_is_retested_once(self):
        first = "LRxL-R" * 32
        self.assertEqual(set(allocation(first, "unit", SINGLE_GAP, None)[2]), sole_gaps(first))

    def test_pair_verification_checks_shared_retests_and_first_bank(self):
        first = "LLx" * 64
        session = "test"
        idx = allocation(first, "1", "A", None)[2]
        second = "R" * len(idx)
        arms = {arm: dict(id=f"{session}-{arm}", first=first, first_sha="a"*64, second_sha="b"*64,
                          retests=idx, second=second, probe=None, probe_sha=None, flag=None, reverse=False,
                          answers=compact_answers(first, idx, second, False)) for arm in ARMS}
        row = dict(arms=arms, waves=dict(ids=idx, sha256="c"*64))
        self.assertEqual(verify_pair(row, session, 1)["shared_retests"], 64)
        candidate = arms[SINGLE_GAP]
        candidate["first_sha"] = "d"*64
        with self.assertRaisesRegex(ValueError, "same first bank"):
            verify_pair(row, session, 1)
        candidate["first_sha"] = "a"*64
        candidate["second"] = "L" + second[1:]
        candidate["answers"] = compact_answers(first, idx, candidate["second"], False)
        with self.assertRaisesRegex(ValueError, "shared retest"):
            verify_pair(row, session, 1)

    def test_completion_can_introduce_a_wrong_answer(self):
        changes = transitions(["CL?", "BR?", "CRL"], ["CLL", "BRL", "?RL"], ["CLL", "BRR", "CRL"])
        self.assertEqual(changes, {"incomplete_to_exact": 1, "incomplete_to_complete_wrong": 1,
                                   "exact_to_incomplete": 1})

    def test_gate_rejects_complete_wrong_in_either_channel(self):
        def arm(n, wrong):
            return {"old_to_new": {"episodes": {"exact": n, "complete_wrong": wrong}}}
        totals = {c: {"arms": {"A": arm(100, 10), SINGLE_GAP: arm(111, 10)}} for c in CONDITIONS}
        self.assertTrue(all(gates(totals).values()))
        for channel in ("baseline", "bias"):
            k = channel + "_right"
            totals[k]["arms"][SINGLE_GAP] = arm(111, 11)
            self.assertFalse(gates(totals)[channel + "/complete_wrong_bounded"])
            totals[k]["arms"][SINGLE_GAP] = arm(111, 10)
        totals["baseline_right"]["arms"][SINGLE_GAP] = arm(109, 10)
        self.assertFalse(gates(totals)["normal_gain_at_least_32"])
