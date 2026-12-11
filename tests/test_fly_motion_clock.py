import unittest
from itertools import repeat

from tools.fly_motion_clock import track
from tools.odor_memory import CUES, Memory
from tools.odor_walk import DT, walk_positions


class MotionClockTest(unittest.TestCase):
    def test_first_step_changes_drift_and_diffusion_by_different_factors(self):
        memory = Memory()
        memory.experience(CUES[0], 1)
        def first(dt, noise):
            return next(walk_positions(memory, 1, 0, step_dt=dt, steps=repeat(noise)))
        drift = first(DT, (0,0))
        original = first(DT, (.5,-.2))
        slow = first(DT/4, (.5,-.2))
        self.assertGreater(drift[0], 0)
        for b, a, c in zip(drift, original, slow):
            self.assertAlmostEqual(c, b/4 + (a-b)/2)

    def test_path_includes_origin_and_within_side_motion(self):
        _, length = track([(.3,0),(.3,.4),(.3,.4)], 1)
        self.assertEqual(length, .7)
