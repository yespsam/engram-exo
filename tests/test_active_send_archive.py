import importlib.util
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from engram.active_packet import decode_sidecar
from engram.packet_bank import fixture, read_archive


STAMP = "2000-01-01T00:00:00Z"


class ActiveSendArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.pred = self.root / "predictions.json"
        self.wave = self.root / "waveform.exo"
        self.wave.write_bytes(fixture()[0])
        self.out = self.root / "summary.json"
        rows = [dict(trial=f"t{i}", decoded="left", readings=dict(first="right", last="right"))
                for i in range(12)]
        rows[0]["readings"]["last"] = "left"
        rows[1].update(decoded=None, readings=dict(first=None, last=None))
        self.blind = dict(protocol="exo-paired-send/1", session="bench", status="complete",
                          origin="synthetic", trials=rows)
        self.pred.write_text(json.dumps(self.blind))

    def cli(self, *extra):
        return subprocess.run([sys.executable, "-m", "tools.active_send_archive", str(self.pred),
                               str(self.wave), "--subject-id", "P02", "--timestamp-utc", STAMP,
                               "--output", str(self.out), *map(str, extra)], capture_output=True)

    def test_paired_fields_survive_and_retry_is_idempotent(self):
        result = self.cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        original = self.out.read_bytes()
        report = json.loads(original)
        bundle = self.root / report["archive_directory"]
        wave, ledger, manifest = read_archive((bundle / "archive.nor").read_bytes())
        self.assertEqual(wave, self.wave.read_bytes())
        self.assertEqual(ledger, (bundle / "packets.asend.jsonl").read_bytes())
        self.assertEqual(json.loads(manifest)["packets_sha256"], hashlib.sha256(ledger).hexdigest())
        packets = decode_sidecar(ledger)
        self.assertEqual([p["trial_id"] for p in packets], [r["trial"] for r in self.blind["trials"]])
        self.assertEqual([p["delivery_status"] for p in packets], ["retry", "unknown"] + ["delivered"] * 10)
        self.assertEqual([p["intent_label"] for p in packets], ["unknown"] * 2 + ["right"] * 10)
        self.assertEqual(report["damage_check"]["verify_exit"], 2)
        self.assertEqual(report["damage_check"]["extract_exit"], 2)
        self.assertFalse(report["damage_check"]["extraction_created"])
        self.assertEqual(self.cli().returncode, 0)
        self.assertEqual(self.out.read_bytes(), original)

    def test_stale_receipt_and_wrong_session_leave_previous_output_intact(self):
        self.assertEqual(self.cli().returncode, 0)
        original = self.out.read_bytes()
        pins = json.loads(original)
        receipt = self.root / "receipt.json"
        for key in ("predictions_sha256", "packets_sha256"):
            receipt.write_text(json.dumps(dict(pins, **{key: "0" * 64})))
            result = self.cli("--receipt", receipt)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"SHA-256 differs", result.stderr)
            self.assertEqual(self.out.read_bytes(), original)
        self.assertEqual(self.cli("--session-id", "other").returncode, 2)
        self.assertEqual(self.out.read_bytes(), original)

    def test_answer_bearing_input_and_output_alias_rejected_before_publish(self):
        self.blind["trials"][0]["studied"] = "right"
        self.pred.write_text(json.dumps(self.blind))
        before = self.pred.read_bytes()
        result = self.cli()
        self.assertEqual(result.returncode, 2)
        self.assertFalse(result.stdout)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.cli("--output", self.pred).returncode, 2)
        self.assertEqual(self.pred.read_bytes(), before)

    @unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),
                         "active-send exporter uses the research environment")
    def test_active_send_sources_and_trials_from_frozen_prediction(self):
        self.pred.write_text(json.dumps(dict(trials=[49, 51], predictions=dict(eeg=[1, 0], eye=[0, 1], pre=[1, 1]))))
        result = self.cli("--session-id", "archive-P02")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(self.out.read_bytes())
        wave, ledger, _ = read_archive((self.root / report["archive_directory"] / "archive.nor").read_bytes())
        self.assertEqual(wave, self.wave.read_bytes())
        self.assertEqual(report["trials"], 2)
        self.assertEqual(report["packets_by_source"], {"active_send_eeg": 2, "eog_control": 2, "prestim_control": 2})
        self.assertEqual([p["intent_label"] for p in decode_sidecar(ledger)], ["yes","no","yes","no","yes","yes"])
