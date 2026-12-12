from math import hypot, sqrt
import unittest
from unittest.mock import patch

from tools import fly_contour_heading as model, fly_straight_bouts
from tools.odor_memory import Memory, CUES


class ContourHeadingTests(unittest.TestCase):
    def test_tangent_continues_motion_and_ignores_gradient_sign(self):
        for gradient in [(3., 4.), (-3., -4.)]:
            self.assertEqual(model.carry(gradient, (1., 0.)), (.8, -.6))
            self.assertEqual(model.carry(gradient, (-1., 0.)), (-.8, .6))
        self.assertEqual(model.carry((3., 0.), (1., 0.)), (0., 0.))
        self.assertEqual(model.carry((3., 4.), (0., 0.)), (0., 0.))
        self.assertEqual(model.carry((0., 0.), (0., 1.)), (0., 1.))

    def test_proposal_length_is_independent_of_direction(self):
        for raw in [(0., 0.), (.05, -.2), (.2, .4), (0., -model.SIGMA)]:
            for tangent in [(0., 0.), (0., 1.), (-.8, .6)]:
                self.assertAlmostEqual(hypot(*model.steer(raw, tangent)), hypot(*raw))
        self.assertEqual(model.steer((0., -model.SIGMA), (0., 1.)), (0., -model.SIGMA))
        dx, dy = model.steer((model.SIGMA, 0.), (0., 1.))
        self.assertAlmostEqual(dx, model.SIGMA / sqrt(2))
        self.assertAlmostEqual(dy, dx)

    def test_wall_contact_clears_heading_after_no_actual_motion(self):
        samples = iter([(20., 0.), (1., 0.), (0., 1.)])
        path = model.contour_positions(Memory(), 1, samples)
        self.assertEqual(next(path), (1., 0.))
        self.assertEqual(next(path), (1., 0.))
        self.assertEqual(next(path), model.unit(1., model.SIGMA))

    def test_reflection_and_locked_controls(self):
        memory = Memory()
        memory.experience(CUES[0], 1)
        paths = []
        for side in (-1, 1):
            steps = iter([(0., 0.), (0., 1.), (side, -1.)])
            path = model.contour_positions(memory, side, steps)
            points = [next(path) for _ in range(3)]
            self.assertGreater(side * points[0][0], 0)
            paths.append([(side * x, y) for x, y in points])
            locked = fly_straight_bouts.trajectories(memory, side, 31)
            current = model.trajectories(memory, side, 31)
            for old, new in zip(locked, current):
                self.assertEqual(set(new), set(model.RULES))
                self.assertEqual(old, {rule: new[rule] for rule in old})
        self.assertEqual(*paths)
        self.assertEqual(model.RULES[:2], ('baseline', 'contour_heading'))

    def test_prior_bout_seeds_are_excluded(self):
        for old in fly_straight_bouts.SEEDS.values():
            with patch.dict(model.SEEDS, initial=old):
                with self.assertRaisesRegex(ValueError, 'Master seed collision'):
                    model.seed_plan()
