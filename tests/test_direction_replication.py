import unittest
from unittest.mock import patch

try:
    import numpy as np
    from tools.direction_replication import ocular_directions, occurrences, pre_response_input, scored_person
except ModuleNotFoundError as exc:
    if exc.name not in ("numpy", "scipy"):
        raise
    np = None


@unittest.skipIf(np is None, "requires research dependencies")
class DirectionReplicationTests(unittest.TestCase):
    def test_final_pair_ends_before_cutoff(self):
        times = np.arange(-800, 2252, 2)
        data = np.broadcast_to(times, (2, 3, len(times))).copy()
        data[:, :, times >= 1250] = 999999
        r = pre_response_input(data, [1, 0], [2, 0], times)
        np.testing.assert_array_equal(r["times"], np.arange(-796, 1249, 4))
        np.testing.assert_array_equal(r["data"][0, 1], r["times"] - 1)

    def test_ocular_scores_depend_only_on_calibration_and_current_row(self):
        theta = np.arange(8) * np.pi / 4
        features = np.column_stack([np.sin(theta), np.cos(theta), np.zeros((8, 2))])
        bins = np.tile(np.arange(8), 3)
        data = np.tile(features, (4, 1))
        original = ocular_directions(data, len(bins), bins)
        np.testing.assert_array_equal(original.argmax(axis=1), np.arange(8))
        data[-1] = 1e5
        np.testing.assert_array_equal(ocular_directions(data, len(bins), bins)[:-1], original[:-1])

    def test_interleaved_conditions_and_complete_groups(self):
        names = np.tile([f"item{i}" for i in range(80)], 14)
        conditions = np.repeat([1, 2] * 7, 80)
        angles = np.tile((np.arange(80) % 8) * 45 + 24., 14)
        source = dict(train_items=names[:39], test_items=names[39:80])
        early, groups, _ = occurrences(names, conditions, source)
        self.assertTrue(early.max() < groups.min())
        self.assertTrue((conditions[groups] == 2).all())
        self.assertEqual(groups[0].tolist(), [759, 919, 1079])
        record = dict(names=names, condition=conditions, angles=angles, clicks=angles.copy(),
                      artifact=np.zeros(len(names), int))
        record["artifact"][groups[0, 1]] = 1
        record["clicks"][groups[1, 2]] = 270.
        record["clicks"][groups[2]] = (angles[groups[2]] + 180) % 360
        raw = {i: (names[i], rep, np.arange(16, dtype=float)) for g in groups for i, rep in zip(g, (5, 6, 7))}
        with patch("tools.direction_replication.read_target", return_value=record):
            audit, _, table = scored_person((1, None, None, False, source), raw)
            self.assertEqual(audit["test"], dict(candidates=41, artifact=1, unknown_target=0,
                                                 unknown_click=1, included=39))
            self.assertIn(names[groups[2, 0]], table["item"])
            np.testing.assert_array_equal(table["bin"], (angles[groups[2:, 0]] // 45).astype(int))
            np.testing.assert_array_equal(table["ocular"][0], np.arange(8, 16))
            raw.pop(groups[0, 1])
            with self.assertRaisesRegex(ValueError, "Missing or extra"):
                scored_person((1, None, None, False, source), raw)
