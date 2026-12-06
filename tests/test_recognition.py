import unittest

from tools.recognition_data import align


def recognition_fixture():
    rows, markers = [], []
    for i in range(300):
        task, code = ("Search", 10) if i < 150 else ("Memorization", 20)
        category = ("Target", "Distractor", "New (Lure)")[i % 3]
        rows.append(dict(task_num=i // 150 + 1, trial_num=i % 150 + 1, task=task,
                         obj_type=category, conf=4, rk_judg="Know", rt_conf="0.24"))
        markers.append(f"Mk{i+1}=Stimulus, {code + 1 + i % 3},{1001 + 5000*i},1,0")
    return rows, markers


class AlignmentTests(unittest.TestCase):
    def test_one_based_samples_and_encoding_markers(self):
        rows, markers = recognition_fixture()
        markers.insert(0, "Mk0=Stimulus, 101,1,1,0")
        targets = align(rows, "\n".join(markers))
        self.assertEqual(len(targets), 100)
        self.assertEqual(targets[0][0], 1000)

    def test_shifted_marker_or_impossible_response_rejected(self):
        rows, markers = recognition_fixture()
        with self.assertRaises(ValueError):
            align(rows, "\n".join(markers[1:] + markers[:1]))
        rows[0]["conf"] = 2
        with self.assertRaises(ValueError):
            align(rows, "\n".join(markers))


try:
    import numpy as np
except ImportError:
    np = None


@unittest.skipIf(np is None, "install research requirements for the signal tests")
class RecognitionSignalTests(unittest.TestCase):
    def test_windows_exclude_baseline_and_stop_at_800_ms(self):
        from tools.recognition import potentials
        raw = np.zeros((1, 1100, 1))
        raw[0, :200, 0] = 3
        raw[0, 500:700, 0] = 7
        raw[0, 700:1000, 0] = 9
        raw[0, 1000:, 0] = 30000
        np.testing.assert_array_equal(potentials(raw, [0]), [[4, 6]])

    def test_gaze_window_and_incomplete_tail(self):
        from tools.recognition_gaze import parse
        lines = ["SAMPLES GAZE RIGHT", "MSG 1000 obj_img", "1300 12 15 5",
                 "1500 . . .", "1799 20 40 6", "1800 999 999 999",
                 "MSG 2506 rate_conf", "MSG 3200 TRIAL_RESULT 0",
                 "MSG 4000 obj_img", "END 4050"]
        result = parse(lines)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["features"], [12, 15, 5, 0, 20, 40, 6, .5])
        self.assertEqual(result[0]["prompt_ms"], 1506)


@unittest.skipIf(np is None, "install research requirements for the holdout tests")
class ObjectHoldoutTests(unittest.TestCase):
    def test_partition_is_order_independent_and_excludes_crossed_cells(self):
        from tools.recognition_objects import partition, split
        catalog = {f"{scene}-{i}": scene for scene in "ABCDEFGHIJ" for i in range(10)}
        train_items, test_items = partition(catalog)
        self.assertEqual(partition(dict(reversed(list(catalog.items())))), (train_items, test_items))
        self.assertEqual(len(set(train_items) & set(test_items)), 0)
        self.assertCountEqual(train_items + test_items, catalog)
        for scene in set(catalog.values()):
            self.assertEqual(sum(catalog[name] == scene for name in test_items), 5)
        a, b = train_items[0], test_items[0]
        train, test, log = split(np.array([20, 20, 21, 21]), np.array([a, b, a, b]), catalog)
        self.assertEqual(train.tolist(), [True, False, False, False])
        self.assertEqual(test.tolist(), [False, False, False, True])
        self.assertEqual(sum(log["unused_trials"].values()), 2)

    def test_crossed_bootstrap_counts_sparse_draws_and_duplicate_cells(self):
        from tools.recognition_objects import crossed_interval
        y = np.array([0, 1, 0, 1])
        ids, objects = np.array([21, 21, 22, 22]), np.array(["a", "b", "a", "b"])
        catalog = {"a": "room", "b": "room"}
        result = crossed_interval(y, y, ids, objects, catalog, list(catalog), draws=1000)
        self.assertEqual(result["percentile_95"], [1, 1])
        self.assertLess(result["usable_draws"], 1000)
        self.assertGreater(result["skipped_person_occurrences"], 0)
        with self.assertRaisesRegex(ValueError, "Repeated"):
            crossed_interval(y, y, ids, np.array(["a", "a", "a", "b"]), catalog, list(catalog))


@unittest.skipIf(np is None, "install research requirements for the paired comparison")
class OcularIncrementTests(unittest.TestCase):
    def test_balanced_gain_and_raw_transition_counts_have_different_weights(self):
        from tools.ocular_increment import paired_scores

        y = np.array([0, 0, 0, 1, 0, 1, 1, 1])
        base = np.array([1, 1, 0, 1, 0, 1, 1, 1])
        combined = np.array([0, 0, 0, 0, 0, 1, 1, 1])
        ids = np.repeat([21, 22], 4)
        items = np.tile(list("abcd"), 2)
        catalog = dict.fromkeys("abcd", "room")
        result = paired_scores(y, base, combined, ids, items, catalog, list(catalog))
        self.assertEqual(result["transitions"], dict(corrected=2, lost=1, both_correct=5, both_wrong=0))
        self.assertEqual(result["transitions_by_class"]["Know"]["corrected"], 2)
        self.assertEqual(result["transitions_by_class"]["Remember"]["lost"], 1)
        self.assertAlmostEqual(result["delta"], -1 / 12)

    def test_paired_interval_shares_draws_and_changes_sign_on_swap(self):
        from tools.recognition_objects import crossed_interval

        y = np.tile([0, 1, 0, 1], 2)
        ids = np.repeat([21, 22], 4)
        items = np.tile(list("abcd"), 2)
        catalog = dict.fromkeys("abcd", "room")
        base = np.array([1, 1, 0, 1, 1, 0, 0, 1])
        combined = np.array([0, 1, 0, 0, 0, 0, 0, 1])

        def interval(first, second):
            return crossed_interval(y, first, ids, items, catalog, list(catalog), draws=2000,
                                    baseline_predictions=second)["percentile_95"]

        self.assertEqual(interval(base, base), [0, 0])
        np.testing.assert_allclose(interval(combined, base), -np.array(interval(base, combined))[::-1])
