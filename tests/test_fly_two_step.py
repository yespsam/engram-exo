import unittest

from tools.fly_two_step import ranked, two_step


class TwoStepTest(unittest.TestCase):
    def test_each_innovation_affects_two_steps_only(self):
        steps = [(2, -4), (0, 0), (0, 0), (-2, 6)]
        self.assertEqual(list(two_step(steps)), [(1,-2), (1,-2), (0,0), (-1,3)])

    def test_contributions_keep_the_signed_remainder_and_stable_ties(self):
        rows = [dict(id=k, delta=n) for k,n in [('01-B',2),('00-B',2),('01-A',2),('00-A',2),('04-A',-1)]]
        self.assertEqual(ranked(rows,1), dict(ids=['00-A','00-B','01-A'],subtotal=6,remainder=1))
        self.assertEqual(ranked(rows,-1), dict(ids=['04-A'],subtotal=-1,remainder=8))
