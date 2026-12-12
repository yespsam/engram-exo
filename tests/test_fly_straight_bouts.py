from itertools import islice, repeat
import unittest

from tools import fly_odor_adaptation, fly_straight_bouts
from tools.fly_straight_bouts import bout_positions
from tools.odor_memory import CUES, Memory


class StraightBoutTests(unittest.TestCase):
    def test_turns_only_on_segment_boundary_and_consumes_every_frame(self):
        samples = iter([(3, 4)] + [(-8, 0)] * 4 + [(0, -1)] + [(1, 0)] * 4)
        positions = list(islice(bout_positions(Memory(), 1, samples), 10))
        for i, (x, y) in enumerate(positions, 1):
            self.assertAlmostEqual(x, .018 * min(i, 5))
            self.assertAlmostEqual(y, .024 * min(i, 5) - .03 * max(0, i - 5))
        self.assertIsNone(next(samples, None))

    def test_zero_proposal_and_wall_projection(self):
        stationary = bout_positions(Memory(), -1, repeat((0, 0)))
        self.assertEqual(list(islice(stationary, 5)), [(0, 0)] * 5)
        samples = iter([(1, 0)] * 35 + [(-1, 0)])
        walk = list(islice(bout_positions(Memory(), 1, samples), 36))
        self.assertEqual(walk[33:35], [(1, 0), (1, 0)])
        self.assertAlmostEqual(walk[35][0], .97)

    def test_read_weights_steer_the_bout_and_both_controls_are_locked_walks(self):
        memory = Memory()
        memory.experience(CUES[0], 1)
        for side in (-1, 1):
            x, y = next(bout_positions(memory, side, repeat((0, 0))))
            self.assertAlmostEqual(x, .03 * side)
            self.assertEqual(y, 0)
        original = fly_odor_adaptation.trajectories(memory, 1, 31)
        current = fly_straight_bouts.trajectories(memory, 1, 31)
        self.assertEqual(fly_straight_bouts.RULES[:2], ('baseline', 'straight_bouts'))
        for before, after in zip(original, current):
            for rule in ('baseline', 'odor_adaptation'):
                self.assertEqual(before[rule], after[rule])
