import unittest

from tools.fly_crossing_depth import counts, excursions, observed_distance


class CrossingDepthTest(unittest.TestCase):
    def test_initial_gaps_boundary_and_last_entry(self):
        # Initial and post-gap positions are not entries. Depth equality qualifies.
        path = [1, -.12, .25, .1, None, -.1, .12, 0, -.4, .1]
        self.assertEqual(counts(list(excursions(path)), .25),
                         dict(returned_shallow=1, reached_depth=1, censored=2))
        self.assertEqual(list(excursions([.1, None, -.2, 0, .1])), [])

    def test_depth_reached_before_end_or_gap(self):
        self.assertEqual(list(excursions([-.1, .01, .5, None, -.1, .3])),
                         [(.5, False), (.3, False)])

    def test_projection_is_signed_and_independent_of_port_orientation(self):
        self.assertEqual(observed_distance((3, 1.5, 2, 3, 2, -1)), .25)
        self.assertEqual(observed_distance((3, 1.5, 2, -1, 2, 3)), -.25)
        self.assertEqual(observed_distance((3, 1, 2, 3, 2, -1)), 0)
        for point in [None, ('NA', 0, 0, 1, 0, -1), (0, 0, 1, 1, 1, 1)]:
            self.assertIsNone(observed_distance(point))
