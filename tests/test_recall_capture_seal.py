"""A capture seal describes array values and layout independently of ZIP packaging."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    import numpy as np
    from tools.paired_recall_inputs import capture_digests
except ModuleNotFoundError as exc:
    if exc.name not in {"numpy", "scipy"}:
        raise
    capture_digests = None


@unittest.skipIf(capture_digests is None, "requires research dependencies")
class CaptureSealTests(unittest.TestCase):
    def test_repack_and_corrupt(self):
        arrays = dict(session="test", origin="synthetic", rate_hz=250, unit="uV", channels=["P8"],
                      sample=[0, 1], uv=np.array([[1], [2]], dtype="<f4"), green_left=[0, 1], green_right=[1, 0])
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"capture.npz"
            np.savez_compressed(path, **arrays)
            seal = capture_digests(path)
            arrays = dict(reversed(list(arrays.items())))
            np.savez(path, **dict(arrays, uv=arrays["uv"].astype(">f4")))
            self.assertEqual(capture_digests(path), seal)
            for change in (arrays["uv"] + 1, arrays["uv"].ravel(), arrays["uv"].astype("f8")):
                np.savez(path, **dict(arrays, uv=change))
                self.assertNotEqual(capture_digests(path)["uv"], seal["uv"])
            del arrays["sample"]
            np.savez(path, **arrays)
            with self.assertRaisesRegex(ValueError, "array roster"):
                capture_digests(path)
