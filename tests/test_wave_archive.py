import io
import unittest
import zipfile

try:
    import numpy as np
    from tools.wave_archive import METHODS, decode, encode, nor_roundtrip, zip_entry
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class WaveArchiveTests(unittest.TestCase):
    def setUp(self):
        wave = np.random.default_rng(519).normal(size=(3, 8, 200))
        wave[0, 0, 0] = -0.0
        self.wave = wave

    def test_roundtrip_all_methods_through_nor(self):
        for method in METHODS:
            with self.subTest(method=method):
                blob = encode(self.wave, [0, 7, 99], 26, "a" * 64, method)
                meta, actual = decode(nor_roundtrip(blob))
                self.assertEqual(meta["source_trial_zero_based"], [0, 7, 99])
                expected = self.wave.astype("<f2").astype("<f8") if method == "float16-deflate" else self.wave
                self.assertEqual(expected.astype("<f8").tobytes(), actual.tobytes())

    def test_valid_zip_with_changed_lossless_signal_fails_sha_check(self):
        blob = encode(self.wave, [1, 2, 3], 26, "a" * 64, "shuffle-deflate")
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(blob)) as src, zipfile.ZipFile(out, "w") as dst:
            zip_entry(dst, "metadata.json", src.read("metadata.json"))
            payload = bytearray(src.read("samples.bin"))
            payload[3] ^= 1
            zip_entry(dst, "samples.bin", payload)
        with self.assertRaisesRegex(ValueError, "checksum"):
            decode(out.getvalue())

    def test_refuses_ambiguous_trial_ids_and_float16_overflow(self):
        with self.assertRaisesRegex(ValueError, "indices"):
            encode(self.wave, [1, 1, 3], 26, "a" * 64, "raw")
        self.wave[1, 0, 0] = 100000
        with self.assertRaisesRegex(ValueError, "float16 range"):
            encode(self.wave, [1, 2, 3], 26, "a" * 64, "float16-deflate")
