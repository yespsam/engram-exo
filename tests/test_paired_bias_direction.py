import unittest

import numpy as np

from tools.paired_bias_direction import check_delta
from tools.paired_probe_capture import DIRECTIONS, classify


class BiasDirectionTests(unittest.TestCase):
    def test_leftward_intervention_only_in_locked_channels_and_window(self):
        before = np.zeros((180, 10), dtype=np.float32)
        before[0, 0] = np.nan
        after = before.copy()
        after[55:85, :8:2] = -5
        after[55:85, 1:8:2] = 5
        events = [(10, 1)]
        check_delta(before, after, events, -5)
        with self.assertRaisesRegex(ValueError, "wrong physical intervention"):
            check_delta(before, after, events, 5)
        after[56, 8] = 1
        with self.assertRaisesRegex(ValueError, "outside"):
            check_delta(before, after, events, -5)

    def test_missing_signal_must_remain_at_the_same_sample(self):
        before = np.zeros((180, 10), dtype=np.float32)
        before[5, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "missing-signal mask"):
            check_delta(before, np.nan_to_num(before), [(10, 1)], 0)


class PhysicalProbeFlagTests(unittest.TestCase):
    def inputs(self, pairs):
        cues, rows, packets = [], [], []
        for i, (fst, last) in enumerate(pairs):
            ident = str(i)
            cues.append(dict(trial=ident, physical=DIRECTIONS[i]))
            rows.append(dict(trial=ident, decoded=fst, readings=dict(first=fst, last=last)))
            status = ("unknown" if fst is None else ("retry" if fst != last else "delivered"))
            packets.append(dict(trial_id=ident, delivery_status=status, intent_label=fst if status == "delivered" else "unknown"))
        return cues, dict(trials=rows), packets

    def test_flag_requires_all_four_and_both_commands(self):
        for directions, expected in ((DIRECTIONS, "not_unilateral"), (["left"]*4, "unilateral_left"),
                                     (["right"]*4, "unilateral_right")):
            self.assertEqual(classify(*self.inputs(zip(directions,directions)))["verdict"], expected)
        for last in (("left","right"), (None,None)):
            args = self.inputs([("left","left")]*3+[last])
            self.assertEqual(classify(*args)["verdict"], "indeterminate")

    def test_reject_partial_duplicate_or_mismatched_evidence(self):
        for change in ("missing", "duplicate", "packet"):
            cues, predictions, packets = self.inputs(zip(DIRECTIONS,DIRECTIONS))
            if change == "missing":
                cues.pop()
            elif change == "duplicate":
                cues[-1]["trial"] = cues[0]["trial"]
            else:
                packets[0]["intent_label"] = "right"
            with self.assertRaises(ValueError):
                classify(cues, predictions, packets)
