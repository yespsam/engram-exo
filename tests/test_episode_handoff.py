import unittest

from engram.episode_reader import EPISODES, IDS, RANK_SEED, recall
from engram.retest_policy import selection
from tools.episode_score import compare


class EpisodeHandoffTests(unittest.TestCase):
    def setUp(self):
        base = dict(subject_id="synthetic", session_id="handoff-baseline", source="synthetic_fixture")
        self.first = [dict(base, trial_id=t, delivery_status="delivered", action="left") for t in IDS]
        self.first[1].update(delivery_status="retry")
        del self.first[1]["action"]
        chosen = selection([e["delivery_status"] for e in self.first], EPISODES, RANK_SEED, prioritize=True)
        self.second = [dict(self.first[i]) for i in chosen]

    def test_retrieves_by_field_id_and_leaves_missing_visit_unknown(self):
        report = recall(self.first[::-1], self.second[::-1])
        self.assertEqual(report["answers"][0], dict(object="cup", first=None, last="left"))
        self.assertEqual(report["answers"][1], dict(object="cup", first="left", last="left"))

    def test_rejects_cross_session_duplicates_or_unallocated_results(self):
        for broken in (self.second[:-1], self.second + self.second[:1],
                       [dict(row, session_id="handoff-bias") for row in self.second]):
            with self.assertRaises(ValueError):
                recall(self.first, broken)

    def test_wrong_object_and_wrong_order_scored_separately(self):
        a = dict(object="cup", first="left", last="right")
        observed = [dict(a, object="ball"), dict(a, first="right", last="left"), dict(a, first=None)]
        result = compare([a] * 3, observed)
        self.assertEqual(result["order_on_moves"], dict(correct=1, reversed=1, other_known=0, unknown=1))
        self.assertEqual(result["episodes"], dict(exact=0, complete_wrong=2, incomplete=1))
