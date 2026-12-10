import unittest

from tools.odor_walk_bouts import HIGH, LOW, TIE, measure, segments


class BoutsTest(unittest.TestCase):
    def test_gaps_ties_and_censoring(self):
        # The first and last runs and those cut by missing or equidistant frames are censored.
        frames = [HIGH,HIGH,LOW,LOW,HIGH,None,LOW,TIE,HIGH,LOW]
        m = measure(segments(frames))
        self.assertEqual(m['switches'], 3)
        self.assertEqual(m['complete'], {HIGH: [], LOW: [2]})
        self.assertEqual(m['clipped'], {HIGH: 3, LOW: 2})
        self.assertEqual(m['opportunities'], {HIGH: 3, LOW: 2})
        self.assertEqual(m['exits'], {HIGH: 2, LOW: 1})
        self.assertAlmostEqual(m['occupancy'], 4.5/9)

    def test_short_crossing_and_disconnected_confirmation(self):
        frames = [HIGH]*15 + [LOW]*14 + [HIGH]*2 + [LOW]*15 + [None] + [HIGH]*15
        m = measure(segments(frames))
        self.assertEqual(m['stable_switches'], 1)
        self.assertEqual(m['switches'], 3)

    def test_no_exits(self):
        m = measure(segments([HIGH]*900))
        self.assertEqual(m['switches'], 0)
        self.assertEqual(m['occupancy'], 1)
        self.assertEqual(m['clipped'][HIGH], 1)
        self.assertEqual(m['complete'][HIGH], [])
        self.assertEqual(m['opportunities'][HIGH], 899)
