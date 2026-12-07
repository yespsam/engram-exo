import unittest
from itertools import product

from tools.game_save import before_save
from tools.unfinished_route import CAMPS, checkpoint, reference, register, restore, run


class UnfinishedRouteTests(unittest.TestCase):
    def test_flag_alone_and_parity_have_exact_candidate_sets(self):
        role = before_save(-1, True)
        for pos, flag, kind in product(CAMPS, CAMPS, ("complete", "parity", "missing")):
            possible = {p for p in CAMPS if kind == "missing" or p == pos or
                        (kind == "parity" and p % 2 == pos % 2)}
            tasks = restore(checkpoint(role, pos, kind))
            answers = [task.send(flag)[0] for task in tasks]
            self.assertCountEqual(answers, [reference(p, 0, flag) for p in possible])
            for task in tasks:
                task.close()

    def test_incorrect_delivery_does_not_consume_unique_registration(self):
        inbox = []
        for name, camp in (("wrong", 1), ("first_correct", 0), ("later_correct", 0)):
            register(inbox, name, camp, 0)
        self.assertEqual(inbox, ["first_correct"])

    def test_live_handoff_and_isolated_restore_across_every_route(self):
        results = run()
        conditions = results["conditions"]
        self.assertEqual(conditions["complete"]["identical_final_save"], 64)
        self.assertEqual(conditions["complete"]["both_unique_correct_for_own_flags"], 64)
        self.assertEqual(conditions["moved_position"]["restored_unique_correct_own_target"], 0)
        self.assertEqual(conditions["moved_position"]["restored_one_camp_beyond_target"], 64)
        self.assertEqual(conditions["different_flag"]["both_unique_correct_for_own_flags"], 64)
        self.assertEqual(conditions["different_flag"]["identical_final_save"], 0)
        self.assertEqual(results["single_inbox_winners"], {"A_then_B": {"A": 64}, "B_then_A": {"B": 64}})
        for kind, limit in (("complete", 64), ("parity", 32), ("missing", 16)):
            self.assertEqual(results["forced_guess_bounds"][kind]["best_single_guess_correct"], limit)
