import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec("flygym"), "uses the separate FlyGym research environment")
class FlyStrideTests(unittest.TestCase):
    def test_landing_uses_start_of_first_sustained_contact(self):
        from tools.fly_stride import touchdown
        import numpy as np
        tip = np.zeros(3)
        contact = (tip, 0., np.array([1., 2.]))
        air = (tip, 0., None)
        seq = [contact] * 8 + [air] + [contact] * 10
        self.assertIsNone(touchdown(seq[:-1]))
        self.assertEqual(touchdown(seq), {"ms": 1., "xy_mm": [1., 2.]})

    def test_peak_fraction_excludes_incomplete_excursions(self):
        from tools.fly_stride import peak_fractions
        self.assertEqual(peak_fractions([3, 0, 1, 3, 1, 0, 3]), [0.5])
        self.assertEqual(peak_fractions([4, 4, 4]), [])
