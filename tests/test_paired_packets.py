from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from engram.active_packet import decode_sidecar
from engram.paired_packets import paired_sidecar
from tools.paired_memory_score import check_packets, grade_packets


STAMP = "2026-12-09T00:00:00Z"


def blind():
    trials = [dict(trial=str(i), decoded="left", readings=dict(first="right", last="right"),
                   controls=dict(eye="left", pre="right")) for i in range(12)]
    trials[1]["readings"]["last"] = "left"
    trials[2].update(decoded=None, readings=dict(first=None, last=None), controls=dict(eye=None, pre=None))
    return dict(protocol="exo-paired-send/1", session="test", status="complete", origin="synthetic", trials=trials)


class PairedPacketTests(unittest.TestCase):
    def test_two_readings_override_ten_and_preserve_missing_attempts(self):
        b = blind()
        blob = paired_sidecar(b, "synthetic", STAMP, "agreement")
        rows = check_packets(b, blob)
        self.assertEqual([(r["intent_label"], r["delivery_status"]) for r in rows[:3]],
                         [("right", "delivered"), ("unknown", "retry"), ("unknown", "unknown")])
        self.assertEqual(len(rows), 12)
        key = dict(b, trials=[dict(trial=row["trial"], studied="left", report="right",
                                   send_end_ms=1, report_ms=2, feedback_ms=None) for row in b["trials"]])
        score = grade_packets(b, key, rows)
        self.assertEqual(score["wrong_recall_delivered"], 10)
        self.assertEqual(score["packet_status"], {"retry": 1, "unknown": 1, "delivered": 10})

    def test_legacy_ten_stream_and_no_post_score_fields(self):
        b = blind()
        for row in b["trials"]:
            del row["readings"]
        ten = decode_sidecar(paired_sidecar(b, "synthetic", STAMP, "ten"))
        self.assertEqual(ten[0]["intent_label"], "left")
        with self.assertRaisesRegex(ValueError, "two frozen"):
            paired_sidecar(b, "synthetic", STAMP, "agreement")
        for field in ("key", "studied", "report"):
            bad = deepcopy(b)
            bad["trials"][0][field] = "left"
            with self.assertRaises(ValueError):
                paired_sidecar(bad, "synthetic", STAMP, "ten")

    def test_scorer_checks_both_seals_before_opening_key_or_exporting(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            predictions, packets = root / "pred.json", root / "packets.jsonl"
            predictions.write_text(json.dumps(blind()))
            packets.write_bytes(paired_sidecar(blind(), "synthetic", STAMP, "agreement"))
            pred_hash = hashlib.sha256(predictions.read_bytes()).hexdigest()
            packet_hash = hashlib.sha256(packets.read_bytes()).hexdigest()
            out = root / "scored.jsonl"
            for a, b, message in ((pred_hash, "bad", b"packet file differs"),
                                  ("bad", packet_hash, b"Prediction file differs")):
                check = subprocess.run([sys.executable, "-m", "tools.paired_memory_score", str(predictions),
                                        str(root / "absent-key"), "--packets", str(packets), "--prediction-sha256", a,
                                        "--packets-sha256", b, "--export-packets", str(out)], capture_output=True)
                self.assertEqual(check.returncode, 2)
                self.assertIn(message, check.stderr)
                self.assertFalse(check.stdout)
                self.assertFalse(out.exists())

    def test_decisions_checked_by_trial_and_source(self):
        b = blind()
        blob = paired_sidecar(b, "synthetic", STAMP, "agreement")
        for damaged in (blob.replace(b'"trial_id":"1"', b'"trial_id":"100"'),
                        blob.replace(b'"retry"', b'"unknown"'),
                        blob.replace(b'"synthetic_fixture"', b'"active_send_eeg"')):
            with self.assertRaises(ValueError):
                check_packets(b, damaged)
        b["trials"][1]["readings"]["last"] = None
        with self.assertRaisesRegex(ValueError, "missing signal"):
            paired_sidecar(b, "synthetic", STAMP, "agreement")
