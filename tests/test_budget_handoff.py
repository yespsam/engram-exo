import unittest

from engram.retest_policy import final_label, selection
from tools.budget_score import decision, score_block


class BudgetTests(unittest.TestCase):
    def test_identical_rank_and_exact_budget_with_few_or_many_conflicts(self):
        for conflicts in (0, 5, 20, 40):
            statuses = ["retry"] * conflicts + ["delivered"] * (60 - conflicts)
            priority = selection(statuses, 20, 42011, prioritize=True)
            random = selection(statuses, 20, 42011, prioritize=False)
            self.assertEqual(len(set(priority)), 20)
            self.assertEqual(len(set(random)), 20)
            self.assertEqual(sum(i < conflicts for i in priority), min(conflicts, 20))
            if not conflicts:
                self.assertEqual(priority, random)

    def test_contradiction_withdraws_and_non_delivery_does_not_erase(self):
        self.assertIsNone(final_label("right", "left"))
        self.assertIsNone(final_label(None, None))
        self.assertEqual(final_label("right", None), "right")
        self.assertEqual(final_label(None, "left"), "left")
        self.assertEqual(final_label("left", "left"), "left")

    def test_counterfactual_retests_are_hidden_from_unselected_policy(self):
        seed = 42011
        first = [["left", "right"]] * 20 + [["left", "left"]] * 40
        statuses = [decision(x)[0] for x in first]
        a = selection(statuses, 20, seed, prioritize=True)
        b = selection(statuses, 20, seed, prioritize=False)
        row = dict(first=first, priority=a, random=b, second={str(i): ["right", "right"] for i in set(a+b)})
        score = score_block(row, ["right"] * 30 + ["left"] * 30, seed)
        self.assertEqual(score["priority"]["undelivered"], 0)
        self.assertGreater(score["random"]["undelivered"], 0)
        row["random"] = []
        with self.assertRaises(ValueError):
            score_block(row, ["right"] * 30 + ["left"] * 30, seed)
