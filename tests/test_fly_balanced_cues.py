from itertools import islice
from math import exp, sqrt
import unittest

from tools.fly_balanced_cues import CueClock, measure
from tools.odor_memory import Memory
from tools.odor_walk import DT, walk_positions


class BalancedCueTest(unittest.TestCase):
    def test_inclusive_balance_depends_on_value_and_position(self):
        clock = CueClock((1, 0.5), 1)
        self.assertEqual(clock.step_dt(0, 0), DT/4)
        self.assertEqual(clock.step_dt(0.1, 0), DT)
        self.assertEqual(clock.step_dt(-0.1, 0), DT/4)
        self.assertEqual(clock.slow_frames, 2)
        for values in ((0, 0), (1, 0), (0, 1), (1, 0.499)):
            self.assertEqual(CueClock(values,-1).step_dt(0, 0), DT)

    def test_clock_scales_the_actual_drift_and_exploration(self):
        clock = CueClock((1, 1), 1)
        points = walk_positions(Memory([8]*64), 1, 0, steps=[(0,1),(0,0)],
                                dt_at_position=clock.step_dt)
        (x1,y1),(x2,y2) = islice(points,2)
        self.assertEqual((x1,x2), (0,0))
        self.assertAlmostEqual(y1, sqrt(2*0.08*DT)/2)
        gy = -8*y1*exp(-2*(0.6**2+y1*y1))
        self.assertAlmostEqual(y2, y1+0.55*DT/4*gy)
        self.assertEqual(clock.slow_frames, 2)

    def test_empty_cues_leave_both_walks_identical(self):
        record = measure(Memory(), 1, 37)
        self.assertEqual(record['slow_frames'], 0)
        for field in ('states', 'path_length'):
            self.assertEqual(record[field]['baseline'], record[field]['balanced_cues'])
