from array import array
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from chip.spi import SpiBank
from engram.cartridge import CAPACITY, NorBank, Recording, decode, encode, program_image
from engram.experiment import from_csv, measure, synthetic


class SerialFlashFixture:
    """Executable model of only the six SPI commands used by the off-body driver."""
    def __init__(self):
        self.bank = NorBank()
        self.enable = False
        self.writes = []

    def transfer(self, data):
        op = data[0]
        address = int.from_bytes(data[1:4], "big")
        if op == 0x9f:
            return [0, 0xef, 0x40, 0x15]
        if op == 0x05:
            return [0, 2*int(self.enable)]
        if op == 0x06:
            self.enable = True
            return [0]
        if op == 0x03:
            return [0]*4 + list(self.bank.data[address:address+len(data)-4])
        if op == 0x02 and self.enable:
            self.bank.program(address, bytes(data[4:]))
            self.enable = False
            self.writes.append(address)
            return [0]*len(data)
        raise AssertionError(op)


class CartridgeTests(unittest.TestCase):
    def test_roundtrip_and_provenance(self):
        rec = synthetic()
        loaded = decode(encode(rec))
        self.assertEqual(loaded, rec)
        self.assertGreater(measure(loaded)["target_minus_standard_uv"], 0)
        self.assertEqual(loaded.source, 0)

    def test_checksums_and_truncation(self):
        original = encode(synthetic())
        for index in (5, 27, 31, 63, 64, len(original)-1):
            damaged = bytearray(original)
            damaged[index] ^= 1
            with self.assertRaises(ValueError):
                decode(damaged)
        with self.assertRaises(ValueError):
            decode(original[:-1])

    def test_event_bounds_and_nonfinite(self):
        rec = Recording(1, "bench:Pz", 128, array("f", [1.0]), [(1, 1)])
        with self.assertRaises(ValueError):
            encode(rec)
        rec.events.clear()
        rec.samples[0] = float("nan")
        with self.assertRaises(ValueError):
            encode(rec)

    def test_csv_requires_continuous_sample_indices(self):
        for rows in ("0,1,target\n2,2,\n", "0,0,unknown\n", "0,1,\n0,1,\n"):
            with self.assertRaises(ValueError):
                from_csv(io.StringIO("sample,uv,cue\n"+rows), 256, "Pz", 1)
        rec = from_csv(io.StringIO("sample,uv,cue\n0,1.25,standard\n"), 256, "Pz", 1)
        self.assertEqual(decode(encode(rec)), rec)

    def test_epoch_edges_and_artifacts(self):
        rec = Recording(0, "bench", 100, array("f", [0.0])*220, [(0, 1), (100, 2)])
        rec.samples[135] = 151
        self.assertEqual(measure(rec)["excluded"], {"edge": 1, "peak_to_peak_gt_150uv": 1})
        self.assertIsNone(measure(rec)["target_minus_standard_uv"])

    def test_nor_constraints(self):
        bank = NorBank()
        bank.program(255, b"\x00")
        for address, data in [(255, b"\xff"), (255, b"xx"), (CAPACITY, b"x")]:
            with self.assertRaises(ValueError):
                bank.program(address, data)

    def test_spi_write_read_retry_and_occupied_bank(self):
        fixture = SerialFlashFixture()
        chip = SpiBank(fixture.transfer)
        image = encode(synthetic())
        self.assertGreater(chip.write_cartridge(image), 0)
        self.assertEqual(fixture.writes[-1], 0)
        self.assertEqual(chip.snapshot(), program_image(image))
        self.assertEqual(chip.write_cartridge(image), 0)
        before = chip.snapshot()
        with self.assertRaises(ValueError):
            chip.write_cartridge(encode(synthetic(44)))
        self.assertEqual(chip.snapshot(), before)

    def test_robot_rejects_fault_before_output(self):
        image = program_image(encode(synthetic()))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"bank.nor"
            path.write_bytes(image)
            cmd = ["build/exo-robot", str(path)]
            result = json.loads(subprocess.check_output(cmd))
            self.assertEqual((result["samples"], result["frames"]), (6400, 200))
            for bad in (image[:100], image[:-1]+b"\x00", image[:64]+bytes(1)+image[65:]):
                path.write_bytes(bad)
                failed = subprocess.run(cmd + ["--trace"], capture_output=True)
                self.assertNotEqual(failed.returncode, 0)
                self.assertFalse(failed.stdout)
