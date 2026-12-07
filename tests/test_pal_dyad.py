import unittest

import numpy as np

from tools import pal_dyad as dyad


class PALDyadTests(unittest.TestCase):
    def test_matching_maximizes_count_before_minimizing_delay(self):
        def trial(n, said, delay):
            return dyad.Trial(n, 2, 0, said, delay)
        left = [trial(1,0,1_500_000), trial(2,0,1_700_000)]
        right = [trial(3,1,1_530_000), trial(4,3,1_440_000)]
        pairs, gap = dyad.matched_trials(left, right)
        self.assertEqual(pairs, [(0,1), (1,0)])
        self.assertEqual(gap, 230_000)

    def test_blocks_latency_bin_position_and_same_response_status(self):
        x = dyad.Trial(1, 2, 0, 0, 1_990_000)
        y = dyad.Trial(2, 2, 0, 3, 1_990_000)
        for invalid in (y._replace(delay=2_000_000), y._replace(query=3),
                        y._replace(cue=4), y._replace(said=0), y._replace(delay=1_739_999)):
            self.assertEqual(dyad.matched_trials([x], [invalid]), ([], 0))
        self.assertEqual(dyad.matched_trials([x], [y._replace(delay=1_740_000)])[1], 250_000)

    def test_swapping_assignment_reverses_scores_and_shared_clock_ties(self):
        a = np.array([1., 7., 4., 3., 5., 2.])
        b = np.array([2., 3., 6., 5., 7., 1.])
        self.assertEqual(dyad.assign(a,b,1,2), 1.)
        self.assertEqual(dyad.assign(a,b,2,1), 0.)
        self.assertEqual(dyad.assign(a,a,1,2), .5)
        self.assertEqual(dyad.assign(4*a+3,b,1,2), 1.)

    def test_five_choice_removes_prompt_and_shares_tied_first(self):
        t = dyad.Trial(3, 1, 0, 4, 1_250_000)
        s = np.array([9.,1.,5.,2.,5.,1.])
        self.assertEqual(dyad.noncue_first(s,t), .5)
        self.assertEqual(s[0], 9.)
