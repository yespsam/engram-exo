import math
import unittest
from itertools import islice

from tools.odor_memory import CUES, Memory
from tools.odor_walk import DT, walk_positions


class StepInertiaTests(unittest.TestCase):
    def path(self, steps, *, memory=None, inertia=True):
        walk = walk_positions(memory or Memory(), 1, 0, steps=steps, step_inertia=inertia)
        return list(islice(walk, len(steps)))

    def test_from_rest_and_after_direction_reversal(self):
        steps = [(1, -1), (-1, 1), (0, 0)]
        scale = math.sqrt(2 * .08 * DT)
        for (x, y), expected in zip(self.path(steps), (.5, .25, .125)):
            self.assertAlmostEqual(x, expected * scale)
            self.assertAlmostEqual(y, -expected * scale)
        self.assertEqual(self.path(steps, inertia=False)[1], (0, 0))

    def test_carries_projected_displacement_at_the_wall(self):
        scale = math.sqrt(2 * .08 * DT)
        positions = self.path([(4 / scale, 0), (-2 / scale, 0)])
        self.assertAlmostEqual(positions[0][0], 1)
        self.assertAlmostEqual(positions[1][0], .5)

    def test_blends_learned_drift_as_well_as_noise(self):
        memory = Memory()
        for _ in range(4):
            memory.experience(CUES[0], 1)
        steps = [(0, 0)]
        x, y = self.path(steps, memory=memory, inertia=False)[0]
        self.assertGreater(x, 0)
        self.assertEqual(self.path(steps, memory=memory)[0], (x / 2, y / 2))
