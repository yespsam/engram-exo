from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engram.active_packet import encode_sidecar
from engram.ownership_reader import FILES, SESSION, STAMPS, claims, read
from engram.packet_bank import fixture, program_archive, read_archive
from tools.ownership_design import LOGS, checked_logs, removed_fields
from tools.ownership_score import event_truth, provenance, tally, unlinked_worlds


class OwnershipTests(unittest.TestCase):
    def test_visit_binding_and_zero_feedback(self):
        first = "LLLRRR" + "."*186
        result = claims(first, "."*192)
        self.assertEqual(result[:4], "Y???")  # The second visit's object does not match its address.
        self.assertEqual(claims("LLL" + "."*189, "..R" + "."*189)[:2], "??")

    def test_removed_first_visit_never_uses_second_even_for_equal_feedback(self):
        for second_feedback in "LR":
            first = "..." + "LR" + second_feedback + "."*186
            result = claims(first, "."*192)
            self.assertEqual(result[:2], "??")
            self.assertEqual(result[2:4], "Y?" if second_feedback == "L" else "?Y")
        self.assertEqual(len(removed_fields()), 32)
        with self.assertRaises(ValueError):
            claims("."*192, "L" + "."*191)

    def test_event_reference_counts_occurrences_by_chronology(self):
        block = [[1,1],[0,1],[0,0],[1,0]]
        self.assertEqual(event_truth([block]*16), [1,0,1,0]*16)
        t = tally("Y??Y??", [0,0,1])
        self.assertEqual((t["correct_claim"], t["false_claim"], t["own_unknown"], t["other_unknown"]), (1,1,2,2))

    def test_two_owner_assignments_have_one_observable_projection(self):
        full = {"i":"old-K", "j":"old-M"}
        self.assertEqual(provenance(sorted(full.values()), full, "i"), ["old-K"])
        self.assertEqual(len(provenance(sorted(full.values()), dict(i=None,j=None), None)), 2)
        logs = [dict(trace=k, actor=v, blocks=[k]) for k,v in full.items()]
        observed = unlinked_worlds(logs, {"trace":None,"files":{}}, {"claims":"Y?"})
        self.assertEqual(len(observed), 2)
        self.assertEqual(len(set(observed.values())), 1)
        with self.assertRaises(ValueError):
            unlinked_worlds(logs, {"trace":"i"}, {})

    def test_independent_reference_digest_required(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for f in LOGS:
                (root/f).write_bytes(b"{}\n")
            pins = {n:sha256((root/n).read_bytes()).hexdigest() for n in LOGS}
            (root/"receipt.json").write_text(json.dumps(pins))
            self.assertEqual(len(checked_logs(root, root/"receipt.json")), 3)
            (root/"events.jsonl").write_bytes(b"{}\n{}\n")
            with self.assertRaisesRegex(ValueError, "digest"):
                checked_logs(root, root/"receipt.json")

    def test_read_one_archive_rejects_notes_and_mismatched_companion(self):
        wave, _, _ = fixture()
        p = dict(schema="asend.v0", source="synthetic_fixture", model_version="paired-agree4x2-v1",
                 subject_id="synthetic", session_id=SESSION, trial_id="f-e00-q0", timestamp_utc=STAMPS["f"],
                 confidence=None, delivery_status="delivered", intent_label="left",
                 sample_rate_hz=250, window_ms=dict(start=120,end=360))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            def write(packet):
                ledger = encode_sidecar([packet])
                image = program_archive(wave, ledger, created_at=STAMPS["f"])
                _, _, manifest = read_archive(image)
                for name, raw in zip(FILES, (image, ledger, manifest)):
                    (path/name).write_bytes(raw)
            write(p)
            self.assertEqual(read(path)["claims"], "?"*128)
            (path/FILES[1]).write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "detached"):
                read(path)
            write(dict(p, notes="old-K"))
            with self.assertRaisesRegex(ValueError, "metadata"):
                read(path)
