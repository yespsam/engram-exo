import importlib.util
from pathlib import Path
import unittest

from tools.cup_locator_score import N, SEEDS, layout, paired


class CupComparisonTest(unittest.TestCase):
    def test_scored_slots_and_background(self):
        initial, replica = map(layout, SEEDS.values())
        self.assertNotEqual(initial[0], replica[0])
        for slots, background in (initial, replica):
            self.assertEqual(len(slots), N)
            self.assertEqual(slots, [i for i, c in enumerate(background) if c == "."])
            self.assertEqual(background.count("L"), 70)
            self.assertEqual(background.count("R"), 70)

    def test_paired_gains_and_losses(self):
        self.assertEqual(paired([True, False, True], [False, True, True]),
                         dict(n=3, brightness=2, locator=2, gained=1, lost=1, net=0))
        with self.assertRaises(ValueError):
            paired([True], [])


@unittest.skipUnless(importlib.util.find_spec("PIL") and importlib.util.find_spec("numpy"),
                     "research image dependencies unavailable")
class LocatorTest(unittest.TestCase):
    def test_even_height_and_image_edges(self):
        from tools.cup_locator import WIDTH, window_indices
        ix = window_indices([0], [3], 3, 2)[0]
        self.assertEqual(set(ix // WIDTH), {3, 4})
        self.assertEqual(set(ix % WIDTH), {0, 1})

    def test_identical_sides_tie_and_brightness_baseline(self):
        from tools.cup_locator import FRAME, directions
        model = Path(__file__).resolve().parents[1]/"docs/cup-locator/model.json"
        frame = bytes([42])*FRAME
        self.assertEqual(directions(frame, model), [0])
        bright = bytearray(frame)
        bright[42] = 255
        self.assertEqual(directions(frame+bright, None), [0, 1])
        with self.assertRaises(ValueError):
            directions(frame[:-1], model)
