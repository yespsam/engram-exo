import math
import unittest
from itertools import islice

from tools.fly_odor_adaptation import trajectories
from tools.odor_memory import Memory
from tools.odor_walk import DT, walk_positions


class OdorAdaptationTests(unittest.TestCase):
    def test_exposure_is_per_odor_and_lagged_by_one_frame(self):
        # Equal learned values. A kick moves the fly off center and separates the two exposures.
        memory = Memory([8] * 64)
        kick = .4 / math.sqrt(2 * .08 * DT)
        steps = [(kick, 0), (0, 0), (0, 0)]
        points = walk_positions(memory, 1, 0, steps=steps, step_inertia=True, odor_adaptation=True)
        actual = list(islice(points, 3))
        start = .2
        self.assertAlmostEqual(actual[0][0], start)
        previous = start
        exposure = [math.exp(-2 * .6**2) / 15] * 2
        for x, y in actual[1:]:
            drift = 0.
            for index, port in enumerate((.6, -.6)):
                c = math.exp(-2 * (port - start)**2)
                drift += 4 * c * (port - start) * (1 - exposure[index] / 4)
                exposure[index] = (14 * exposure[index] + c) / 15
            previous = (previous + .55 * DT * drift) / 2
            start += previous
            self.assertAlmostEqual(x, start)
            self.assertEqual(y, 0)

    def test_cold_start_resets_exposure_and_preserves_weights(self):
        memory = Memory([8] * 64)
        before = memory.save('weights_only')
        first = trajectories(memory, 1, 29)
        self.assertEqual(memory.save('weights_only'), before)
        self.assertEqual(first, trajectories(Memory.load(before), 1, 29))
        self.assertNotEqual(first[0]['odor_adaptation'], first[0]['step_inertia'])

    def test_empty_archive_matches_inertia_without_odor_drift(self):
        states, lengths = trajectories(Memory(), -1, 31)
        for values in (states, lengths):
            self.assertEqual(values['odor_adaptation'], values['step_inertia'])
