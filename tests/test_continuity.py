import hashlib
import unittest

from tools.continuity_fork import COMMITMENT, SEED, blind_choice, exact, session as fork_session
from tools.continuity_handoff import session as handoff_session


class ContinuityTests(unittest.TestCase):
    def test_blind_choice_uses_only_responses_and_has_a_fixed_tie_rule(self):
        self.assertEqual(blind_choice([[None], [0]], [0]), 1)
        self.assertEqual(blind_choice([[0], [None]], [0]), 0)
        self.assertEqual(blind_choice([[0], [0]], [0]), 0)
        with self.assertRaises(ValueError):
            exact([], [0])
        self.assertEqual(hashlib.sha256(bytes.fromhex(SEED)).hexdigest(), COMMITMENT)

    def test_replica_tape_and_private_delivery(self):
        old = {'old/0':['film', 20, [5., 2.]]}
        result = fork_session('fixture', old, old, b'fixture', None)
        self.assertEqual(result['origin_correct'], 1)
        self.assertEqual(result['origin_views'], 2)
        self.assertTrue(result['common_identical'])
        self.assertEqual(result['tape_new_answered'], 0)
        self.assertEqual(result['private_recipient_correct'], result['challenges'])
        self.assertTrue(result['old_and_shared_retained'])

    def test_sequential_restore_retains_nested_history_and_new_associations(self):
        old = {'old/0':['film', 10, [None, 5.]]}
        result = handoff_session('fixture', old, old, None)
        self.assertTrue(result['log_verified'])
        self.assertTrue(result['paths_identical'])
        self.assertEqual(result['handoff_exact'], result['observations_per_path'])
        self.assertEqual(result['destination_history_correct'], 1)
        self.assertEqual(result['carried_labels_correct'], 16)
        self.assertEqual(result['destination_new_correct'], 16)
        self.assertEqual(result['blind_correct'], 1)
