import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from engram.active_packet import decode_sidecar
from engram.cartridge import CAPACITY, PAGE, program_image, write_sidecar
from engram.packet_bank import FILES, fixture, program_archive, read_archive, write_members


class PacketBankTests(unittest.TestCase):
    def test_members_and_hashes_survive_cold_read(self):
        wave, ledger, manifest = fixture()
        image = program_archive(wave, ledger)
        self.assertEqual(len(image), CAPACITY)
        restored = read_archive(image)
        self.assertEqual(restored, (wave, ledger, manifest))
        self.assertEqual(decode_sidecar(restored[1]), decode_sidecar(ledger))
        self.assertEqual(program_image(restored[0]), program_image(wave))
        meta = json.loads(manifest)
        self.assertEqual(meta["waveform_sha256"], hashlib.sha256(wave).hexdigest())
        self.assertEqual(meta["packets_sha256"], hashlib.sha256(ledger).hexdigest())

    def test_single_bits_across_bank_and_missing_commit_are_rejected(self):
        wave, ledger, manifest = fixture()
        image = program_archive(wave, ledger)
        for index in (0, 4, 8, PAGE - 1, PAGE, PAGE + len(manifest),
                      PAGE + len(manifest) + len(wave), CAPACITY - 1):
            with self.subTest(index=index), self.assertRaises(ValueError):
                read_archive(image[:index] + bytes([image[index] ^ 1]) + image[index + 1:])
        for broken in (image[:-1], image + b"x", b"\xff" * PAGE + image[PAGE:]):
            with self.assertRaises(ValueError):
                read_archive(broken)

    def test_invalid_or_oversized_inputs_cannot_replace_committed_files(self):
        wave, ledger, _ = fixture()
        for bad_wave, bad_ledger in ((wave[:-1], ledger), (wave, b"{}\n"), (wave, b"x" * CAPACITY)):
            with self.assertRaises(ValueError):
                program_archive(bad_wave, bad_ledger)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "packets.asend.jsonl"
            path.write_bytes(ledger)
            with self.assertRaises(ValueError):
                write_sidecar(path, [decode_sidecar(ledger)[0], {"studied": 1}])
            self.assertEqual(path.read_bytes(), ledger)

    def test_cold_reader_emits_nothing_on_corruption(self):
        wave, ledger, _ = fixture()
        bad = bytearray(program_archive(wave, ledger))
        bad[bad.index(b'"delivered"') + 1] ^= 1
        with tempfile.TemporaryDirectory() as folder:
            image = Path(folder) / "bad.nor"
            dest = Path(folder) / "readback"
            image.write_bytes(bad)
            result = subprocess.run([sys.executable, "-m", "engram.packet_bank", "read",
                                     str(image), str(dest)], capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"checksum", result.stderr)
            self.assertEqual(result.stdout, b"")
            self.assertFalse(dest.exists())

    def test_repeated_extraction_preserves_an_existing_different_archive(self):
        members = fixture()
        with tempfile.TemporaryDirectory() as folder:
            dest = Path(folder) / "set"
            write_members(dest, members)
            write_members(dest, members)
            (dest / FILES[1]).write_bytes(b"different")
            with self.assertRaisesRegex(ValueError, "different archive"):
                write_members(dest, members)
            self.assertEqual((dest / FILES[1]).read_bytes(), b"different")
