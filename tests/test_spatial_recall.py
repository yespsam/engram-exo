import unittest

try:
    import numpy as np
    from tools.spatial_recall import first_presentations, item_split, measured_features, side
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class SpatialRecallTests(unittest.TestCase):
    def test_circle_boundary_and_missing_response(self):
        a = [0, 89, 90, 91, 180, 269, 270, 271, 360, np.nan, -1]
        self.assertEqual(side(a).tolist(), [1, 1, -1, 0, 0, 0, -1, 1, 1, -1, -1])

    def test_first_artifact_does_not_admit_later_presentation(self):
        names = np.array(["a", "b", "a", "c", "b"])
        bad = np.array([True, False, False, False, False])
        first = first_presentations(names)
        self.assertEqual(first[~bad[first]].tolist(), [1, 3])

    def test_features_recover_spectral_lateralization_and_exclude_late_samples(self):
        times = np.arange(-1000, 1752, 4)
        wave = np.tile(np.sin(2 * np.pi * 10 * times / 1000), (1, 10, 1))
        wave[:, 0, :] *= 2
        first = measured_features(wave, times)
        np.testing.assert_allclose(first["posterior_alpha"], [[np.log(4), 0, 0, 0]], atol=1e-12)
        wave[:, :, times >= 1200] = 1e8
        for k, v in measured_features(wave, times).items():
            np.testing.assert_array_equal(v, first[k])

    def test_item_partition_never_splits_repeated_names(self):
        a = [f"{i}.mat" for i in range(120)]
        train, held = item_split(a)
        self.assertEqual((len(train), len(held)), (60, 60))
        self.assertFalse(set(train) & set(held))
        self.assertEqual((train, held), item_split(a[::-1] + a))
