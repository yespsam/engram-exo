from itertools import islice
from math import exp, sqrt
import unittest

from tools.fly_local_odor import ODOR_RADIUS, trajectories
from tools.odor_memory import Memory
from tools.odor_walk import DT, walk_positions


class LocalOdorTest(unittest.TestCase):
    def test_guidance_uses_each_ports_inclusive_two_dimensional_disk(self):
        diffusion = sqrt(2*0.08*DT)
        for direction in (-1, 1):
            for x, y, inside in [(0.1,0,True), (0.2,0,True), (0.09,0,False), (0.2,0.4,False)]:
                with self.subTest(direction=direction, x=x, y=y):
                    x = direction*x
                    path = walk_positions(Memory([8]*64), 1, 0,
                                          steps=[(x/diffusion,y/diffusion),(0,0)], odor_radius=ODOR_RADIUS)
                    (first_x,first_y),(second_x,second_y) = islice(path,2)
                    self.assertAlmostEqual(first_x,x)
                    self.assertAlmostEqual(first_y,y)
                    dx = direction*0.6-x
                    gain = 0.55*DT*4*exp(-2*(dx*dx+y*y)) if inside else 0.
                    self.assertAlmostEqual(second_x,x+gain*dx)
                    self.assertAlmostEqual(second_y,y-gain*y)

    def test_empty_archive_walks_match_with_the_same_noise(self):
        states, lengths = trajectories(Memory(), -1, 37)
        self.assertEqual(states['baseline'],states['local_odor'])
        self.assertEqual(lengths['baseline'],lengths['local_odor'])
