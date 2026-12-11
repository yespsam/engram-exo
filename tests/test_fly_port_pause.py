import unittest

from tools.fly_port_pause import PORTS, PortPause, port_walk
from tools.odor_memory import Memory
from tools.odor_walk import DT, STEPS


class PortPauseTest(unittest.TestCase):
    def test_absence_disk_boundary_and_full_hold_on_both_sides(self):
        for index, port in enumerate(PORTS):
            pause = PortPause()
            for _ in range(29):
                self.assertFalse(pause.hold(port, 0.251))
            self.assertFalse(pause.hold(port, 0.25))
            for _ in range(30):
                self.assertFalse(pause.hold(0, 0))
            self.assertEqual([pause.hold(port, 0.25) for _ in range(46)], [True]*45+[False])
            self.assertEqual(pause.frames[index], 45)
            self.assertEqual(pause.outside[1-index], 29+1+30+46)
            self.assertFalse(pause.hold(port, 0))

    def test_hold_is_real_and_consumes_inputs_on_wall_clock(self):
        diffusion = (2 * 0.08 * DT)**0.5
        innovations = [(0,0)]*STEPS
        innovations[29] = (0.6/diffusion, 0)
        innovations[30:75] = [(-0.9/diffusion, 0)]*45
        innovations[75] = (-0.1/diffusion, 0)
        steps = iter(innovations)
        pause = PortPause()
        path = list(port_walk(Memory(), 1, steps, pause))
        self.assertEqual(len(path), STEPS)
        self.assertEqual(pause.frames, [0, 45])
        self.assertAlmostEqual(path[29][0], 0.6)
        self.assertEqual(path[30:75], [path[29]]*45)
        self.assertAlmostEqual(path[75][0], 0.5)
        self.assertIsNone(next(steps, None))
