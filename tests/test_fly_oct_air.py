import unittest
from tools.fly_oct_air import align


class FollowUpPositionsTest(unittest.TestCase):
    def test_move_missing_tunnel_to_its_original_fly(self):
        self.assertEqual(align([None, .2, .4], [3, 1, 2]), [.2, .4, None])
        self.assertEqual(align([.1, .2, .3], [17, 18, 16], 16), [.3, .1, .2])

    def test_reject_duplicate_or_missing_identity(self):
        with self.assertRaises(ValueError):
            align([.2, .3, .4], [1, 2, 2])
        with self.assertRaises(ValueError):
            align([.2, .3], [1])
