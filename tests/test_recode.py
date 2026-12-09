import unittest

from engram.recode_policy import audit_selection, semantic
from engram.retest_policy import selection
from tools.recode_score import evaluate, score_block


class RecodeTests(unittest.TestCase):
    def test_reserve_then_conflicts_then_fill(self):
        for delivered, conflicts in ((0, 2), (6, 40), (30, 4), (60, 0)):
            statuses = ["delivered"] * delivered + ["retry"] * conflicts + ["unknown"] * (60 - delivered - conflicts)
            reserved, chosen = audit_selection(statuses, 20, 10, 71)
            self.assertEqual(len(set(chosen)), 20)
            self.assertEqual(len(reserved), min(10, delivered))
            self.assertTrue(set(reserved) <= set(chosen))
            self.assertTrue(all(statuses[i] == "delivered" for i in reserved))
            self.assertEqual(sum(statuses[i] == "retry" for i in chosen), min(20 - len(reserved), conflicts))
            self.assertEqual(audit_selection(statuses, 20, 0, 71)[1], selection(statuses, 20, 71, prioritize=True))

    def test_semantic_reversal_and_rejected_counterfactual(self):
        self.assertIsNone(semantic(None, True))
        statuses = ["delivered"] * 60
        reserved, b = audit_selection(statuses, 20, 10, 71)
        a = selection(statuses, 20, 71, prioritize=True)
        row = dict(first=["LL"] * 60, priority=a, audited=b, reserved=reserved,
                   ordinary={str(i): "RR" for i in set(a+b)}, inverse={str(i): "RR" for i in b},
                   wave_sha256=dict(first="0"*64, ordinary_union="1"*64, ordinary_b="1"*64, inverse_c="2"*64))
        counts, transitions = score_block(row, ["left", "right"] * 30, 71)
        self.assertEqual(counts["C"]["correct"], 30)
        self.assertEqual(counts["C"]["undelivered"], 0)
        self.assertEqual(counts["B"]["undelivered"], 20)
        self.assertEqual(counts["B"]["audit_withdrew_wrong"] + counts["B"]["audit_withdrew_correct"], 10)
        self.assertEqual(sum(transitions["B_to_C"].values()), 60)
        del row["inverse"][str(b[0])]
        with self.assertRaisesRegex(ValueError, "selected trials"):
            score_block(row, ["left", "right"] * 30, 71)

    def test_gate_uses_exact_counts_and_checks_cost_of_abstention(self):
        bias = {"A": dict(wrong=100, correct=300), "C": dict(wrong=76, correct=291)}
        base = {"A": dict(wrong=20), "C": dict(wrong=29)}
        self.assertTrue(evaluate(bias, base, 1, 480)["passed"])
        self.assertFalse(evaluate(bias, base, 0, 480)["passed"])
        for counts, key, value in ((bias["C"], "correct", 290), (bias["C"], "wrong", 77), (base["C"], "wrong", 30)):
            old = counts[key]
            counts[key] = value
            self.assertFalse(evaluate(bias, base, 1, 480)["passed"])
            counts[key] = old

    def test_inverse_sender_changes_wave_but_keeps_schedule_noise_and_signed_artifact(self):
        import numpy as np
        from tools.budget_stress import signal

        for seed in (71, 72):
            normal, stim = signal([0, 1], seed, 0, 2, "baseline", 0)
            inverse, inverse_stim = signal([1, 0], seed, 0, 2, "baseline", 0)
            biased, _ = signal([0, 1], seed, 0, 2, "bias", 0)
            rev_biased, _ = signal([1, 0], seed, 0, 2, "bias", 0)
            np.testing.assert_array_equal(stim, inverse_stim)
            response = np.zeros(stim.shape[1], dtype=bool)
            for channel in stim:
                for at in np.flatnonzero(np.diff(channel.astype(int), prepend=0) == 1):
                    response[at+45:at+75] = True
            np.testing.assert_array_equal(normal[:, ~response], inverse[:, ~response])
            self.assertGreater(np.nanmax(np.abs(normal - inverse)), .06)
            np.testing.assert_allclose(biased - normal, rev_biased - inverse, atol=5e-7, equal_nan=True)
            self.assertGreater(np.nanmax(np.abs(biased - normal)), .06)
