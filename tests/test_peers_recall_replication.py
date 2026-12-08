import unittest

from tools.peers_recall_replication import select


class ReplicationRosterTests(unittest.TestCase):
    def test_participant_with_different_same_order_lists_is_still_excluded(self):
        reserved = dict(person="old",lists=[1,2])
        alternative = dict(person="old",lists=[3,4])
        new = dict(person="new",lists=[5,6])
        prior = dict(training={"old":[]},questions=[dict(person="old")])
        plan = dict(matched_position_and_latency=[reserved],same_order=[alternative,new])
        self.assertEqual(select(plan,prior),[new])
        plan["same_order"].append(dict(new))
        with self.assertRaisesRegex(ValueError,"roster"):
            select(plan,prior)

    def test_skip_if_source_and_actual_prior_cohorts_disagree(self):
        plan = dict(matched_position_and_latency=[dict(person="old")],same_order=[dict(person="new")])
        with self.assertRaisesRegex(ValueError,"Previous cohort"):
            select(plan,dict(training={"another":[]},questions=[dict(person="another")]))
