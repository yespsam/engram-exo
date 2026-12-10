"""All voltages and display markers in these reader unit tests are artificial."""
from copy import deepcopy
import unittest

import numpy as np

from source_memory.paired_format import LEADS, SCHEMA
from tools.known_direction_intake import DIRECTIONS, inspect


class DeviceIntakeTests(unittest.TestCase):
    def setUp(self):
        rows = [dict(trial=str(i), green_left=[1,0]*5) for i in range(4)]
        self.log = dict(protocol=SCHEMA, session="unit-test-only", origin="recorded", status="complete", trials=rows)
        self.cues = dict(session=self.log["session"], trials=[dict(trial=r["trial"], physical=s)
                                                               for r,s in zip(rows, DIRECTIONS)])
        sample = np.arange(4*2600)
        left, right = np.zeros(len(sample), np.uint8), np.zeros(len(sample), np.uint8)
        for i,row in enumerate(rows):
            for j, side in enumerate(row["green_left"]):
                at = i*2600+100+j*215
                (left if side else right)[at:at+63] = 1
            end = i*2600+2250
            left[end:end+63] = 1
            right[end+3:end+66] = 1
        uv = np.tile(np.sin(sample*.1)[:,None], (1,len(LEADS)))
        self.cap = dict(session=np.array(self.log["session"]), origin=np.array("recorded"), unit=np.array("uV"),
                        rate_hz=np.array(250), channels=np.array(LEADS), uv=uv, sample=sample,
                        green_left=left, green_right=right)

    def test_four_trials_only_check_interface(self):
        report = inspect(self.log, self.cues, self.cap)
        self.assertEqual(report["check"], "device_file_interface")
        self.assertEqual(report["max_abs_end_skew_samples"], 3)
        self.assertEqual([r["instructed"] for r in report["trials"]], list(DIRECTIONS))
        self.assertEqual([r["flash_count"] for r in report["trials"]], [10]*4)

    def test_synthetic_interruption_missing_case_and_wrong_cues(self):
        wrong = deepcopy(self.cues)
        wrong["trials"][0]["physical"] = "right"
        cases = [(dict(self.log, origin="synthetic"), self.cues, self.cap),
                 (dict(self.log, status="interrupted"), self.cues, self.cap),
                 (self.log, wrong, self.cap),
                 (self.log, self.cues, dict(self.cap, session=np.array("wrong-session"))),
                 (self.log, self.cues, dict(self.cap, sample=np.roll(self.cap["sample"],1))),
                 (self.log, self.cues, dict(self.cap, uv=np.zeros_like(self.cap["uv"])))]
        for log, cues, cap in cases:
            with self.assertRaises(ValueError):
                inspect(log, cues, cap)

    def test_swapped_probes_or_four_sample_skew_refused(self):
        with self.assertRaises(ValueError):
            inspect(self.log, self.cues, dict(self.cap, green_left=self.cap["green_right"],
                                              green_right=self.cap["green_left"]))
        right = self.cap["green_right"].copy()
        right[2253] = 0
        right[2316] = 1
        with self.assertRaises(ValueError):
            inspect(self.log, self.cues, dict(self.cap, green_right=right))
