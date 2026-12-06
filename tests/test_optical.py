import csv
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engram.experiment import synthetic
from source_memory import optical as o
from tools.oddball import transfer
from tools.timing_sensitivity import evaluate


class OpticalTests(unittest.TestCase):
    def setUp(self):
        self.log = o.fixture_log()
        output = io.StringIO()
        o.write_fixture(self.log, output, 256)
        self.data = output.getvalue()

    def report(self, data):
        return o.analyze(self.log, io.StringIO(data))

    def test_signed_offsets_resolution_and_jitter(self):
        report = self.report(self.data)
        self.assertEqual(report["sample_period_ms"], 3.90625)
        self.assertEqual(report["rise_probe_minus_corner"]["median_ms"], 3 * 1000 / 256)
        self.assertEqual(report["fall_probe_minus_corner"]["median_ms"], -2 * 1000 / 256)
        self.assertEqual(report["rise_probe_minus_corner"]["mad_ms"], round(.5 * 1000 / 256, 5))
        self.assertEqual(len(report["pulses"]), 16)

    def test_identical_signals_return_zero(self):
        rows = list(csv.reader(io.StringIO(self.data)))
        for r in rows[1:]:
            r[-2] = r[-1]
        report = self.report("\n".join(",".join(row) for row in rows))
        for side in ("rise", "fall"):
            self.assertEqual(report[side+"_probe_minus_corner"]["max_abs_ms"], 0)

    def test_dropped_duplicate_mixed_source_or_rate(self):
        rows = self.data.splitlines()
        cases = [rows[:4]+rows[5:], rows[:4]+[rows[3]]+rows[4:]]
        for old, new in (("synthetic","sensor"), ("256","1000"), (self.log["session"],"bad")):
            cases.append(rows[:2]+[rows[2].replace(old,new)]+rows[3:])
        for bad in cases:
            with self.assertRaises(ValueError):
                self.report("\n".join(bad))

    def test_extra_and_missing_pulse(self):
        bad = self.data.replace(",2,0,0\n", ",2,1,0\n", 1)
        with self.assertRaisesRegex(ValueError, "extra pulse"):
            self.report(bad)
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.report("\n".join(self.data.splitlines()[:1000]))

    def test_wrong_width_or_spacing_cannot_pair(self):
        for field in ("fall_frame_ms","rise_frame_ms"):
            log = deepcopy(self.log)
            log["pulses"][1][field] += 220
            if field == "rise_frame_ms":
                log["pulses"][1]["fall_frame_ms"] += 220
            with self.assertRaisesRegex(ValueError, "does not match"):
                o.analyze(log, io.StringIO(self.data))

    def test_capture_and_render_labels_are_checked_independently(self):
        with self.assertRaisesRegex(ValueError,"requires a completed browser log"):
            self.report(self.data.replace("synthetic","sensor"))
        self.log["render_origin"] = "browser"
        self.assertEqual(self.report(self.data)["capture_origin"], "synthetic")
        self.assertEqual(self.report(self.data.replace("synthetic","sensor"))["capture_origin"], "sensor")

    def test_file_hashes_and_failure_preserves_previous_report(self):
        with TemporaryDirectory() as tmp:
            render, samples, out = [Path(tmp)/n for n in ("render.json","samples.csv","out.json")]
            render.write_text(json.dumps(self.log))
            samples.write_bytes(self.data.replace("\n","\r\n").encode())
            report = o.analyze_files(render, samples, out)
            self.assertEqual(report["input_sha256"]["samples"], hashlib.sha256(samples.read_bytes()).hexdigest())
            saved = out.read_bytes()
            samples.write_text(self.data.replace(",3,0,0\n", ",4,0,0\n", 1))
            with self.assertRaises(ValueError):
                o.analyze_files(render, samples, out)
            self.assertEqual(saved, out.read_bytes())
            with self.assertRaises(ValueError):
                o.analyze_files(render, samples, samples)

    def test_offscreen_or_invalid_geometry(self):
        for bad in ({"dpr":0}, {"probe_xy":[-1,30]}, {"viewport":[float("nan"),800]}):
            log = deepcopy(self.log)
            log["geometry"].update(bad)
            with self.assertRaises(ValueError):
                o.validate_render(log)


class TimingSensitivityTests(unittest.TestCase):
    def test_zero_shift_matches_original_benchmark_on_common_trials(self):
        train, test = synthetic(43), synthetic(44)
        result = evaluate(train, test)
        zero = next(r for r in result["scenarios"] if r["shift_samples"] == 0)
        baseline = transfer(train, test)
        self.assertEqual(zero["changed_vs_zero"], 0)
        self.assertEqual((zero["tp"], zero["tn"]), (baseline["tp"], baseline["tn"]))
        self.assertEqual(zero["shift_ms"], 0)
