import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from tools.direction_metrics import aligned, tuning_metrics
    from tools.held_direction import HEADER, read_ledger
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class HeldDirectionTests(unittest.TestCase):
    def test_wrap_and_positive_control(self):
        bins = np.tile(np.arange(8), 2)
        cols = np.arange(8)
        vectors = -np.abs((bins[:, None] - cols + 4) % 8 - 4)
        np.testing.assert_array_equal(aligned(vectors, bins)[:, 4], np.zeros(16))
        result = tuning_metrics(vectors, bins, np.repeat([1, 2], 8), bins, 8, draws=128, shuffles=128)
        self.assertTrue(result["direction_peak_supported"])
        np.testing.assert_allclose(result["peak_hit"]["exact_and_within_one"], [1, 1])
        np.testing.assert_allclose(result["peak_hit"]["random_pairing"], [1/8, 3/8])

    def test_fixed_channel_bias_with_unbalanced_test_angles(self):
        vectors = np.tile(np.arange(8), (8, 1))
        bins = np.array([7, 7, 7, 7, 7, 7, 6, 0])
        result = tuning_metrics(vectors, bins, np.zeros(8, int), np.arange(8), 8, draws=128, shuffles=128)
        np.testing.assert_allclose(result["excess_rank"], 0, atol=1e-12)
        np.testing.assert_allclose(result["slope_interval_95"], 0, atol=1e-12)
        self.assertFalse(result["direction_peak_supported"])
        self.assertEqual(result["one_sided_p"], 1.)

    def test_ledger_integrity_and_schema(self):
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Path(tmp) / "predictions.csv"
            row = [4, "b", 5, 200, *range(8)]
            def write(header, rows):
                with ledger.open("w", newline="") as f:
                    writer = csv.writer(f)
                    writer.writerow(header)
                    writer.writerows(rows)
                return hashlib.sha256(ledger.read_bytes()).hexdigest()
            digest = write(HEADER, [row])
            np.testing.assert_array_equal(read_ledger(ledger, digest)[4][200][2], np.arange(8))
            duplicate_digest = write(HEADER, [row, row])
            with self.assertRaisesRegex(ValueError, "digest"):
                read_ledger(ledger, digest)
            with self.assertRaisesRegex(ValueError, "duplicated"):
                read_ledger(ledger, duplicate_digest)
            with self.assertRaisesRegex(ValueError, "schema"):
                read_ledger(ledger, write(HEADER + ["true_bin"], [row + [2]]))
