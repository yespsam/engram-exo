import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from engram.active_packet import decode_packet, decode_sidecar, encode_packet, encode_sidecar
from engram.downstream import consume
from engram.packet_bank import fixture, program_archive, read_archive


class DownstreamTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / "cold"
        self.directory.mkdir()
        self.wave, ledger, _ = fixture()
        self.rows = decode_sidecar(ledger)

    def write_bundle(self, rows):
        ledger = encode_sidecar(rows)
        image = program_archive(self.wave, ledger, created_at="2000-01-01T00:00:00Z")
        _, packets, manifest = read_archive(image)
        for name, data in (("archive.nor", image), ("packets.asend.jsonl", packets),
                           ("archive.manifest.json", manifest)):
            (self.directory / name).write_bytes(data)

    def cli(self, output):
        return subprocess.run([sys.executable, "-m", "engram.downstream", str(self.directory),
                               "--output", str(output)], capture_output=True)

    def test_actions_retries_and_missing_after_recovery(self):
        self.rows.extend(dict(self.rows[0], trial_id=label, source="active_send_eeg", intent_label=label,
                              notes="bench", controls={"eog_control": "right"}) for label in ("yes", "no"))
        self.write_bundle(self.rows)
        output = self.root / "result.json"
        result = self.cli(output)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(output.read_bytes(), result.stdout)
        report = json.loads(result.stdout)
        self.assertEqual(report["main_counts"], dict(actions=4, retry_requests=1, missing=1))
        self.assertEqual([row["action"] for row in report["events"] if "action" in row],
                         ["right", "left", "yes", "no"])
        fields = {"session_id", "subject_id", "trial_id", "source", "delivery_status"}
        for event, packet in zip(report["events"], self.rows):
            self.assertEqual({name: event[name] for name in fields}, {name: packet[name] for name in fields})
            self.assertEqual(set(event), fields | ({"action"} if packet["delivery_status"] == "delivered" else set()))
        self.assertEqual(len(report["events"]), len(self.rows))

    def test_controls_and_button_count_only_as_separate_packets(self):
        controls = [dict(self.rows[0], source="eog_control"), dict(self.rows[2], source="eog_control"),
                    dict(self.rows[0], source="prestim_control"), dict(self.rows[0], source="report_button")]
        self.write_bundle([self.rows[0], *controls])
        report = consume(self.directory)
        self.assertEqual(report["other_source_packets"], dict(eog_control=2, prestim_control=1, report_button=1))
        self.assertEqual(report["main_counts"], dict(actions=1, retry_requests=0, missing=0))
        self.assertEqual([row["source"] for row in report["events"]], ["synthetic_fixture"])
        self.write_bundle(controls)
        self.assertEqual(consume(self.directory)["events"], [])

    def test_only_the_embedded_waveform_is_verified(self):
        self.write_bundle(self.rows)
        first = consume(self.directory)
        (self.directory / "waveform.exo").write_bytes(b"different detached waveform")
        self.assertEqual(consume(self.directory), first)
        bank = self.directory / "archive.nor"
        image = bytearray(bank.read_bytes())
        image[image.index(self.wave) + len(self.wave) - 1] ^= 1
        bank.write_bytes(image)
        with self.assertRaises(ValueError):
            consume(self.directory)

    def test_single_byte_damage_in_each_input_has_no_output(self):
        self.write_bundle(self.rows)
        output = self.root / "results" / "actions.json"
        for name in ("archive.nor", "packets.asend.jsonl", "archive.manifest.json"):
            with self.subTest(name=name):
                path = self.directory / name
                original = path.read_bytes()
                path.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
                result = self.cli(output)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")
                self.assertFalse(output.parent.exists())
                path.write_bytes(original)

    def test_no_fallback_to_missing_companion_or_output_over_input(self):
        self.write_bundle(self.rows)
        path = self.directory / "archive.manifest.json"
        original = path.read_bytes()
        result = self.cli(path)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(path.read_bytes(), original)
        link = self.directory / "result-link"
        link.symlink_to(self.root / "outside.json")
        self.assertNotEqual(self.cli(link).returncode, 0)
        self.assertTrue(link.is_symlink())
        path.unlink()
        output = self.root / "prior.json"
        output.write_bytes(b"previous result")
        result = self.cli(output)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(output.read_bytes(), b"previous result")

    def test_scoring_fields_rejected_on_encode_and_decode(self):
        for fields in ({"studied": "right"}, {"key": "left"}, {"controls": {"expected": "no"}},
                       {"notes": '{"expected":"yes"}'}, {"notes": "answer_key=left"}):
            with self.subTest(fields=fields):
                row = dict(self.rows[-1], **fields)
                with self.assertRaises(ValueError):
                    encode_packet(row)
                with self.assertRaises(ValueError):
                    decode_packet(json.dumps(row).encode())
