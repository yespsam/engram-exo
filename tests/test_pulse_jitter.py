import unittest

try:
    import numpy as np
    from tools.pulse_jitter import AMPLITUDE, OFFSETS, WIDTHS, continuous_range, shifted_template
    from tools.signal_injection import TEMPLATE
    from tools.temporal_recall import features
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class PulseJitterTests(unittest.TestCase):
    def test_signed_translation_matches_electrode_samples_at_both_rates(self):
        np.testing.assert_array_equal(shifted_template(0), TEMPLATE)
        for step in (2, 4):
            times = np.arange(-200, 1200, step)
            original = np.random.default_rng(12).normal(size=(2, 10, len(times)))
            record = dict(times=times, channels=list(range(10)), data=original)
            clean = features(record, [0, 1])
            for shift in (-400, -196, -4, 0, 36, 252, 400):
                pulse = ((times >= 500 + shift) & (times < 800 + shift)).astype(float) / 2
                pulse += ((times >= 600 + shift) & (times < 700 + shift)) / 2
                changed = original.copy()
                for row, sign in enumerate((-1, 1)):
                    changed[row, :8:2] += sign * AMPLITUDE * pulse / 2
                    changed[row, 1:8:2] -= sign * AMPLITUDE * pulse / 2
                observed = features(dict(record, data=changed), [0, 1])
                delta = AMPLITUDE * shifted_template(shift)
                np.testing.assert_allclose(observed["temporal_scalp"] - clean["temporal_scalp"],
                                           np.stack([-delta, delta]), atol=1e-12)
                np.testing.assert_array_equal(observed["temporal_ocular"], clean["temporal_ocular"])

    def test_bounds_and_area_for_every_offset(self):
        for shift in OFFSETS:
            self.assertAlmostEqual(shifted_template(shift).sum(), TEMPLATE.sum())
        for shift in (401, -404, 5):
            with self.assertRaises(ValueError):
                shifted_template(shift)

    def test_only_contiguous_passing_widths_contribute_to_limit(self):
        flags = [True] * len(WIDTHS)
        self.assertEqual(continuous_range(flags), dict(last_passing_ms=400, first_failing_ms=None))
        flags[2] = False
        self.assertEqual(continuous_range(flags), dict(last_passing_ms=20, first_failing_ms=40))
        flags[0] = False
        self.assertEqual(continuous_range(flags), dict(last_passing_ms=None, first_failing_ms=0))
