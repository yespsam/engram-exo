import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import CAPACITY, PAGE, program_image
from engram.packet_bank import fixture, manifest_bytes, program_archive


class PacketVerifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wave, cls.ledger, cls.manifest = fixture()
        cls.image = program_archive(cls.wave, cls.ledger)
        cls.stamp = "2000-01-01T00:00:00Z"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_cli(self, name, data, sidecar=None, manifest=None):
        path = self.root / name
        path.write_bytes(data)
        cmd = [sys.executable, "-m", "engram", "packet-verify", str(path)]
        for flag, raw, dest in (("--sidecar", sidecar, "packets.jsonl"), ("--manifest", manifest, "manifest.json")):
            if raw is not None:
                member = self.root / dest
                member.write_bytes(raw)
                cmd.extend((flag, str(member)))
        return subprocess.run(cmd, capture_output=True)

    def rejected(self, run):
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(run.stdout, b"")
        self.assertTrue(run.stderr)
        self.assertNotIn(b"Traceback", run.stderr)

    def test_both_manifest_versions_packed_compact_and_padded(self):
        for stamp in (None, self.stamp):
            manifest = manifest_bytes(self.wave, self.ledger, stamp)
            archive = program_archive(self.wave, self.ledger, created_at=stamp)
            for name, image in (("archive.nor", archive), ("wave.exo", self.wave),
                                ("wave.nor", program_image(self.wave))):
                with self.subTest(name=name, stamp=stamp):
                    run = self.run_cli(name, image, self.ledger, manifest)
                    self.assertEqual(run.returncode, 0, run.stderr)
                    report = json.loads(run.stdout)
                    self.assertTrue(report["verified"])
                    self.assertEqual(report["packet_count"], 4)
                    for key, blob in (("waveform", self.wave), ("packets", self.ledger), ("manifest", manifest)):
                        self.assertEqual(report[key + "_sha256"], hashlib.sha256(blob).hexdigest())

    def test_one_bit_at_each_archive_region_suppresses_all_output(self):
        for index in (0, 4, 8, PAGE - 1, PAGE, PAGE + len(self.manifest),
                      PAGE + len(self.manifest) + len(self.wave), CAPACITY - 1):
            with self.subTest(index=index):
                bad = bytearray(self.image)
                bad[index] ^= 1
                self.rejected(self.run_cli("bad.nor", bad))

    def test_valid_looking_changed_trial_and_wrong_companions_fail(self):
        changed = self.ledger.replace(b'"trial_id":"1"', b'"trial_id":"0"')
        self.assertEqual(len(decode_sidecar(changed)), 4)
        wrong = manifest_bytes(self.wave, changed)
        for name, data in (("image.nor", self.image), ("wave.exo", self.wave)):
            for ledger, manifest in ((changed, self.manifest), (self.ledger, wrong)):
                self.rejected(self.run_cli(name, data, ledger, manifest))
        for ledger, manifest in ((None, None), (self.ledger, None), (None, self.manifest)):
            self.rejected(self.run_cli("wave.exo", self.wave, ledger, manifest))

    def test_session_id_and_duplicate_manifest_keys_are_checked(self):
        meta = json.loads(manifest_bytes(self.wave, self.ledger, self.stamp))
        pretty = json.dumps(meta, indent=2).encode()
        self.assertEqual(self.run_cli("wave.exo", self.wave, self.ledger, pretty).returncode, 0)
        duplicate = pretty.replace(b'"schema":', b'"schema":"asend.bank.v0","schema":')
        self.rejected(self.run_cli("wave.exo", self.wave, self.ledger, duplicate))
        meta["session_id"] += "-other"
        self.rejected(self.run_cli("wave.exo", self.wave, self.ledger, json.dumps(meta).encode()))

    def test_bad_exo_tail_or_truncated_full_bank(self):
        padded = program_image(self.wave)
        for bad in (self.wave, padded[:-1], padded[:-1] + b"\xfe"):
            self.rejected(self.run_cli("wave.nor", bad, self.ledger, self.manifest))

    def test_hash_matching_malformed_packet_still_rejected(self):
        row = decode_sidecar(self.ledger)[0]
        ledger = encode_sidecar([row]) * 2
        manifest = manifest_bytes(self.wave, ledger)
        self.rejected(self.run_cli("wave.exo", self.wave, ledger, manifest))
