import unittest

try:
    import numpy as np
    from tools.study_direction import candidate_splits, isolated_features, paired_groups
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class StudyDirectionTests(unittest.TestCase):
    def test_power_and_voltage_are_isolated_by_window(self):
        times = np.arange(-800, 2252, 2)
        wave = np.stack([np.sin(2*np.pi*f*times/1000) for f in (10, 30, 8)])[None]
        baseline = np.zeros((1, 2))
        for start in (0, 750):
            power, volts = isolated_features(wave, [0], [0, 1, 2], times, start, baseline)
            self.assertGreater(power[0, 0], 1000 * power[0, 1])
            other = wave.copy()
            other[:, :, (times < start) | (times >= start + 500)] = 12345.
            again = isolated_features(other, [0], [0, 1, 2], times, start, baseline)
            np.testing.assert_array_equal(power, again[0])
            np.testing.assert_array_equal(volts, again[1])

    def test_matches_by_object_even_when_record_orders_differ(self):
        items = np.array([f"item{i:02d}" for i in range(80)])
        names = np.tile(np.r_[items, items[::-1]], 7)
        condition = np.tile(np.repeat([1, 2], 80), 7)
        source = dict(train_items=items[:39], test_items=items[39:])
        splits = candidate_splits(names, condition, source)
        angles = np.array([float(s[-2:]) % 8 * 45 + 22.5 for s in names])
        record = dict(condition=condition, names=names, artifact=np.zeros(len(names), int),
                      angles=angles, clicks=angles.copy())
        study_bad = splits["study"][1][0, 1]
        recall_bad = splits["recall"][1][0, 2]
        self.assertNotEqual(names[study_bad], names[recall_bad])
        record["artifact"][study_bad] = 1
        record["clicks"][recall_bad] = 270
        matched, rows, audit = paired_groups(record, splits)
        self.assertEqual(audit["study"]["test"]["included"], 40)
        self.assertEqual(audit["recall"]["test"]["included"], 40)
        self.assertEqual(len(matched), 39)
        self.assertFalse({names[study_bad], names[recall_bad]} & set(matched))
        for idx in rows.values():
            self.assertTrue((names[idx] == np.array(matched)[:, None]).all())
