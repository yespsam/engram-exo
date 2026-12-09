from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from engram.event_affect_reader import FILES, LINE_BYTES, STAMP, witness
from engram.joint_reader import answers, ledger, read
from engram.packet_bank import program_archive, read_archive
from tools.joint_design import erase, merged, selected
from tools.joint_score import differences, feelings, fidelity_pass


class JointHandoffTests(unittest.TestCase):
    def test_feedback_and_valence_are_separate_even_when_one_is_missing(self):
        original = "LLRL" + "LRLR" + "?"*248
        a = answers(original)
        self.assertEqual((a["claims"][:4], a["feelings"][:2]), ("?YY?", "LR"))
        b = answers(erase(original, [0]))
        self.assertEqual(a["claims"], b["claims"])
        self.assertEqual(b["feelings"][:2], "?R")
        self.assertEqual(differences(a["feelings"], b["feelings"]), 1)

    def test_channel_error_keeps_raw_error_and_separate_attribution(self):
        codes = "LLLR" * 64
        targets = [[0,0,0,0]] * 64
        readout = dict(claims="Y?"*64, feelings="R"*64)
        tx = dict(changed=[], missing=[])
        n = feelings(readout, targets, "intact", tx, codes)
        self.assertEqual((n["opposite"], n["channel_wrong"], n["own_slot_difference"]), (64,64,0))
        n = feelings(readout, targets, "intact", tx, "LLLL"*64)
        self.assertEqual((n["channel_wrong"], n["opposite_with_reader_difference"]), (0,64))
        self.assertTrue(fidelity_pass(dict(eligible=10,event_correct=10,targets=10,opposite=1)))
        self.assertFalse(fidelity_pass(dict(eligible=9,event_correct=10,targets=10,opposite=1)))

    def test_conflicts_share_one_budget_across_fields(self):
        first = "L"*192 + "x"*64
        idx = selected(first, 3)
        self.assertEqual(idx,list(range(192,256)))
        self.assertEqual(merged(dict(first=first,selected=idx,second="R"*64),3), "L"*192+"R"*64)
        with self.assertRaises(ValueError):
            merged(dict(first=first,selected=list(range(64)),second="R"*64),3)

    def test_metadata_and_damage_rejected_before_readout(self):
        def install(folder, sidecar):
            bank = program_archive(witness(), sidecar, created_at=STAMP)
            _, raw, manifest = read_archive(bank)
            for name, member in zip(FILES,(bank,raw,manifest)):
                (folder/name).write_bytes(member)
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            raw = ledger("LR?L"*64)
            self.assertTrue(all(len(x) == LINE_BYTES for x in raw.splitlines(keepends=True)))
            install(folder,raw)
            self.assertEqual(set(read(folder)), {"claims","feelings","files"})
            (folder/FILES[1]).write_bytes(raw[:-1])
            with self.assertRaises(ValueError):
                read(folder)
            lines = raw.splitlines(keepends=True)
            lines[0] = json.dumps(dict(json.loads(lines[0]),notes="unpleasant")).encode() + b"\n"
            install(folder,b"".join(lines))
            with self.assertRaisesRegex(ValueError,"metadata"):
                read(folder)
