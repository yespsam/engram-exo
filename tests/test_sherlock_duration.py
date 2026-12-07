import unittest

from tools.sherlock_duration import anchors, sign_reference


class SherlockDurationTests(unittest.TestCase):
    def test_matlab_inclusive_bounds_center_grid_and_first_valid_bout(self):
        self.assertEqual(anchors([(1, 10), (11, 17), (18, 25), (30, 45)], [2, 3, 4, 2]),
                         {2: 1, 3: 5, 4: 9})
        self.assertEqual(anchors([(1, 6), (8, 13)], [1, 2]), {1: 0})

    def test_ambiguous_and_missing_samples_interrupt_bouts(self):
        self.assertEqual(anchors([(1, 12), (5, 8), (17, 20), (22, 26)], [2, 3, 4, 4]), {})

    def test_participant_signs_include_original_and_zero_deltas(self):
        self.assertEqual(sign_reference([1, 2, 0]), (2, 8))
        self.assertEqual(sign_reference([1, -1]), (3, 4))
