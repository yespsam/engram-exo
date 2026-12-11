from itertools import islice
from math import sqrt
import unittest

from tools.fly_two_step import seed_plan
from tools.fly_variance_restored import restored_steps
from tools.odor_walk import STEPS, gaussian_steps


class RestoredVarianceTest(unittest.TestCase):
    def test_stationary_first_step_and_pairing_through_last_frame(self):
        draws = list(islice(gaussian_steps(37), STEPS+1))
        actual = list(restored_steps(37))
        self.assertEqual(len(actual), STEPS)
        for i, step in enumerate(actual):
            self.assertEqual(step, tuple((a+b)/sqrt(2) for a,b in zip(draws[i-1],draws[i])))

    def test_master_collisions_stop_instead_of_selecting_another_seed(self):
        with self.assertRaisesRegex(ValueError, 'Master seed collision'):
            seed_plan({'initial': 77, 'replication': 77}, (), ())
        with self.assertRaisesRegex(ValueError, 'Master seed collision'):
            seed_plan({'initial': 77, 'replication': 78}, (78,), ())
