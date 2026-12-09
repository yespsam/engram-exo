"""Fault injection at the SPI transfer boundary, with no hardware or spidev."""
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from chip.spi import FileSpi, SpiBank
from engram.cartridge import CAPACITY, PAGE
from engram.packet_bank import fixture, program_archive, read_archive


class SpiFaultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wave, ledger, _ = fixture()
        cls.target = program_archive(wave, ledger)

    def setUp(self):
        self.erased = b"\xff" * CAPACITY
        self.stream = io.BytesIO(self.erased)
        self.model = FileSpi(self.stream)
        self.programmed = []
        self.opcodes = []

    def transfer(self, request):
        self.opcodes.append(request[0])
        if request[0] == 0x02:
            self.programmed.append(int.from_bytes(request[1:4], "big"))
        return self.model.transfer(request)

    def test_wrong_jedec_stops_before_write_enable(self):
        def wrong_chip(request):
            response = self.transfer(request)
            if request[0] == 0x9f:
                response[-1] ^= 1
            return response
        with self.assertRaisesRegex(ValueError, "JEDEC"):
            SpiBank(wrong_chip)
        self.assertEqual(self.opcodes, [0x05, 0x9f])
        self.assertEqual(self.stream.getvalue(), self.erased)

    def test_stuck_busy_after_first_body_program_never_commits_header(self):
        def busy(request):
            response = self.transfer(request)
            if request[0] == 0x05 and self.programmed:
                response[1] |= 1
            return response
        flash = SpiBank(busy)
        with patch("chip.spi.time.monotonic", side_effect=[0, 0.1, 2.1]), patch("chip.spi.time.sleep"):
            with self.assertRaisesRegex(TimeoutError, "busy timeout"):
                flash.write_cartridge(self.target)
        self.assertEqual(self.programmed, [PAGE])
        self.assertEqual(self.stream.getvalue()[:PAGE], self.erased[:PAGE])
        with self.assertRaisesRegex(ValueError, "commit"):
            read_archive(self.stream.getvalue())

    def test_occupied_last_page_rejects_before_any_program(self):
        self.stream.seek(CAPACITY - 1)
        self.stream.write(b"\x00")
        before = self.stream.getvalue()
        flash = SpiBank(self.transfer)
        for action in (flash.check_blank, lambda: flash.write_cartridge(self.target)):
            with self.assertRaisesRegex(ValueError, f"occupied page at {CAPACITY - PAGE}"):
                action()
        self.assertNotIn(0x06, self.opcodes)
        self.assertEqual(self.stream.getvalue(), before)

    def test_write_enable_latch_must_set(self):
        def latch_clear(request):
            response = self.transfer(request)
            if request[0] == 0x05:
                response[1] &= ~2
            return response
        with self.assertRaisesRegex(OSError, "latch"):
            SpiBank(latch_clear).write_cartridge(self.target)
        self.assertIn(0x06, self.opcodes)
        self.assertEqual(self.programmed, [])
        self.assertEqual(self.stream.getvalue(), self.erased)

    def test_bad_page_readback_prevents_commit(self):
        def bad_echo(request):
            response = self.transfer(request)
            if self.programmed and request[0] == 0x03 and len(request) == PAGE + 4:
                response[4] ^= 1
            return response
        with self.assertRaisesRegex(OSError, "page readback failed"):
            SpiBank(bad_echo).write_cartridge(self.target)
        self.assertEqual(self.programmed, [PAGE])
        self.assertEqual(self.stream.getvalue()[:PAGE], self.erased[:PAGE])

    def test_short_snapshot_stops_preflight_before_program(self):
        def short_read(request):
            response = self.transfer(request)
            return response[:-1] if request[0] == 0x03 else response
        with self.assertRaisesRegex(OSError, "incomplete NOR read"):
            SpiBank(short_read).write_cartridge(self.target)
        self.assertNotIn(0x06, self.opcodes)
        self.assertEqual(self.stream.getvalue(), self.erased)

    def test_incomplete_status_is_rejected_before_chip_identification(self):
        def short_status(request):
            response = self.transfer(request)
            return response[:1] if request[0] == 0x05 else response
        with self.assertRaisesRegex(OSError, "incomplete NOR status"):
            SpiBank(short_status)
        self.assertEqual(self.opcodes, [0x05])

    def test_final_whole_bank_mismatch_is_reported_after_header_commit(self):
        def bad_final_snapshot(request):
            response = self.transfer(request)
            if self.programmed and self.programmed[-1] == 0 and request[0] == 0x03 and len(request) > PAGE + 4:
                response[-1] ^= 1
            return response
        with self.assertRaisesRegex(OSError, "bank readback failed"):
            SpiBank(bad_final_snapshot).write_cartridge(self.target)
        self.assertEqual(self.programmed[-1], 0)
        self.assertEqual(self.stream.getvalue(), self.target)

    def test_after_commit_damage_remains_visible_to_archive_decoder(self):
        flash = SpiBank(self.transfer)
        flash.write_cartridge(self.target)
        self.assertEqual(self.programmed[-1], 0)
        self.assertEqual(flash.snapshot(), self.target)
        offset = self.target.index(b'"delivered"') + 1
        self.stream.seek(offset)
        self.stream.write(bytes([self.target[offset] ^ 1]))
        with self.assertRaisesRegex(ValueError, "checksum"):
            read_archive(flash.snapshot())

    def test_read_only_blank_cli_and_missing_bank(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "device.bin"
            cmd = [sys.executable, "-m", "chip.spi", "check-blank", "--file-bank", str(path)]
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertFalse(path.exists())
            path.write_bytes(self.erased)
            good = subprocess.run(cmd, capture_output=True)
            self.assertEqual(good.returncode, 0, good.stderr)
            self.assertIn(str(CAPACITY).encode(), good.stdout)
            path.write_bytes(self.target)
            bad = subprocess.run(cmd, capture_output=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertEqual(bad.stdout, b"")
            self.assertEqual(path.read_bytes(), self.target)
