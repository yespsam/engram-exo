import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from engram.event_affect_reader import FILES, STAMP, ledger, witness
from engram.packet_bank import program_archive, read_archive, write_members
from engram.probe_reader import IDS
from engram.tabletop_controller import decide
from tools.tabletop_score import outcome


class TabletopTest(unittest.TestCase):
    def test_cross_table_unknown_and_corruption(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            symbols = "LR?" * (len(IDS)//3)
            image = program_archive(witness(), ledger(symbols), created_at=STAMP)
            _, side, manifest = read_archive(image)
            write_members(folder, (image, side, manifest), names=FILES)
            self.assertEqual(decide(folder, "near")["commands"], symbols)
            self.assertEqual(decide(folder, "far")["commands"], "RL?" * (len(IDS)//3))
            damaged = bytearray(image)
            damaged[100] ^= 1
            (folder/"archive.nor").write_bytes(damaged)
            with self.assertRaises(ValueError):
                decide(folder, "near")
        self.assertEqual(decide(None, "far")["commands"], "L"*len(IDS))

    def test_contact_not_just_tray_choice(self):
        self.assertEqual(outcome(16, 0, "near", "L"), "retrieved")
        self.assertEqual(outcome(16, -1, "far", "R"), "missed_grip")
        self.assertEqual(outcome(16, 0, "far", "L"), "wrong_tray")
        self.assertEqual(outcome(35, 2, "near", "?"), "abstained")
