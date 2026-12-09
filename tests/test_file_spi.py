from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import PAGE
from engram.packet_bank import fixture, program_archive, read_archive, session_manifest
from chip.spi import file_device, SpiBank


STAMP = "2026-12-09T00:00:00Z"


class FileBankTests(unittest.TestCase):
    def test_versioned_session_manifest_and_legacy_bank(self):
        wave, ledger, old_manifest = fixture()
        self.assertEqual(read_archive(program_archive(wave, ledger))[2], old_manifest)
        meta = session_manifest(ledger, STAMP)
        self.assertNotIn("waveform_sha256", meta)
        self.assertEqual(meta["session_id"], "bench-v0")
        self.assertEqual(meta["model_version"], "archive-fixture-v0")
        self.assertEqual(meta["created_at"], STAMP)
        rows = decode_sidecar(ledger)
        for key in ("session_id", "model_version", "subject_id"):
            bad = [dict(rows[0], **{key: "different"}), *rows[1:]]
            with self.assertRaisesRegex(ValueError, "one subject, session and model"):
                session_manifest(encode_sidecar(bad), STAMP)
        with self.assertRaises(ValueError):
            session_manifest(ledger, "yesterday")

    def test_cli_file_spi_cold_read_idempotent_and_occupied(self):
        wave, ledger, _ = fixture()
        image = program_archive(wave, ledger, created_at=STAMP)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            src, bank, restored = [root / name for name in ("source.nor", "chip.bin", "read.nor")]
            src.write_bytes(image)

            def spi(action, path):
                return subprocess.run([sys.executable, "-m", "chip.spi", action, str(path), "--file-bank", str(bank)],
                                      capture_output=True)

            self.assertEqual(spi("write", src).returncode, 0)
            self.assertIn(b"0 pages", spi("write", src).stdout)
            self.assertEqual(spi("read", restored).returncode, 0)
            self.assertEqual(restored.read_bytes(), image)
            self.assertEqual(read_archive(restored.read_bytes())[:2], (wave, ledger))
            with file_device(bank, True) as transfer:
                self.assertEqual(SpiBank(transfer).status(), 0)
                with self.assertRaisesRegex(ValueError, "without write enable"):
                    transfer([0x02, 0, 1, 0, 0])
            src.write_bytes(wave)
            self.assertNotEqual(spi("write", src).returncode, 0)
            self.assertEqual(bank.read_bytes(), image)
            self.assertNotEqual(spi("read", bank).returncode, 0)
            self.assertEqual(bank.read_bytes(), image)
            bank.write_bytes(image[:PAGE])
            self.assertNotEqual(spi("read", restored).returncode, 0)
