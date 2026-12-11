import base64
import unittest

from tools.fly_exploration_step import own_unit, pack, unpack, zone
from tools.odor_walk import STEPS


class ExplorationStepTest(unittest.TestCase):
    def test_frames_survive_long_runs_and_exact_boundaries(self):
        prefix = [zone(v) for v in (-.25, -.125, 0, .125, .25)]
        self.assertEqual(prefix, [-2, -1, 0, 1, 2])
        frames = prefix + [2]*(STEPS-len(prefix))
        self.assertEqual(unpack(pack(frames)), frames)
        for invalid in (pack(frames[:-1]), pack(frames+[1]), base64.b64encode(bytes([255]))):
            with self.assertRaises(ValueError):
                unpack(invalid)

    def test_reversing_reference_changes_occupancy_only(self):
        frames = [1,-1,2,0,2,-1]
        a, b = [own_unit(frames,t) for t in (0,1)]
        self.assertEqual([a[k] for k in ('returned_shallow','reached_depth','censored')], [1,1,1])
        self.assertAlmostEqual(a.pop('occupancy')+b.pop('occupancy'), 1)
        self.assertEqual(a,b)
