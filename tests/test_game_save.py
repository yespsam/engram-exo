import unittest
from itertools import product

from tools.game_save import Character, SITUATIONS, before_save, choice_matches, encode, receive_trace


class GameSaveTests(unittest.TestCase):
    def test_equal_journals_admit_distinct_choices_after_rescue(self):
        cautious = before_save(-1, True)
        trusting = before_save(1, True)
        self.assertEqual(cautious.save("journal"), trusting.save("journal"))
        risky_offer = SITUATIONS.index((0, 2))
        self.assertFalse(cautious.choices()[risky_offer])
        self.assertTrue(trusting.choices()[risky_offer])

    def test_restored_mood_changes_a_decision_under_pressure(self):
        player = before_save(-1, True)
        partial = Character.load(player.save("journal_trust"))
        full = Character.load(player.save("complete"))
        self.assertEqual(player, full)
        self.assertEqual(full.journal, partial.journal)
        for pressure, expected_choice in ((0, False), (1, True)):
            i = SITUATIONS.index((pressure, 2))
            self.assertEqual(full.choices()[i], expected_choice)
            self.assertFalse(partial.choices()[i])

    def test_forks_retain_the_common_past_and_can_change_independently(self):
        source = before_save(-1, True)
        save = source.save("complete")
        left = Character.load(save).remember("kept", 2, 1)
        right = Character.load(save)
        self.assertEqual(right.save("complete"), save)
        right = right.remember("broke", -2, -1)
        self.assertEqual(left.journal[:-1], source.journal)
        self.assertEqual(right.journal[:-1], source.journal)
        self.assertLess(choice_matches(left, right), len(SITUATIONS))

    def test_clock_aligned_bounds_match_possible_completions_for_a_tick(self):
        for a, x, y in product("01", "01?", "01?"):
            raw = encode([a, x, y])
            feasible = [int(a == bit == "1") for bit in "01"
                        if x in (bit, "?") and y in (bit, "?")]
            if feasible:
                self.assertEqual(receive_trace(raw), [min(feasible), max(feasible)])
            else:
                with self.assertRaises(ValueError):
                    receive_trace(raw)
