import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engram.event_affect_reader import FILES, LINE_BYTES, STAMP, answers, ledger, read, witness
from engram.packet_bank import program_archive, read_archive
from engram.probe_reader import allocation
from tools.event_affect_design import erase, merged, reassociate, schedule
from tools.event_affect_score import comparison, error_gates, shuffle_gates, visit_counts


class EventAffectTests(unittest.TestCase):
    def test_paired_intervention_changes_only_half_the_feelings(self):
        reports, design = schedule(17)
        shifted = reassociate(reports, design)
        self.assertEqual([v[:2] for v in reports], [v[:2] for v in shifted])
        self.assertEqual(sum(a[2] != b[2] for a,b in zip(reports,shifted)), 32)
        for a,b in design["pairs"]:
            self.assertEqual(reports[a][:2], reports[b][:2])
            self.assertNotEqual(reports[a][2], reports[b][2])
            self.assertFalse(a in design["missing_slots"] and b in design["missing_slots"])
        self.assertEqual(len(set(design["missing_slots"])), 16)

    def test_two_answers_independent_and_no_borrow(self):
        visits = answers(erase("LLRLLL?RR" + "?"*183, [0]))
        self.assertEqual(visits[0], dict(object="cup",position="left",feeling=None))
        self.assertEqual(visits[1]["feeling"], "unpleasant")
        self.assertIsNone(visits[2]["object"])
        self.assertEqual(visits[2]["feeling"], "pleasant")

    def test_all_nondecision_headers_and_row_lengths_are_identical(self):
        def metadata(raw):
            rows = []
            for line in raw.splitlines(keepends=True):
                self.assertEqual(len(line), LINE_BYTES)
                p = json.loads(line)
                self.assertNotIn("notes",p)
                for k in ("delivery_status","intent_label"):
                    del p[k]
                rows.append(p)
            return rows
        self.assertEqual(metadata(ledger("L"*192)),metadata(ledger("R?"*96)))

    def test_archive_rejects_notes_and_mismatched_manifest(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            def write(raw):
                image = program_archive(witness(), raw, created_at=STAMP)
                _, _, manifest = read_archive(image)
                for n,data in zip(FILES,(image,raw,manifest)):
                    (p/n).write_bytes(data)
            raw = ledger("R"*192)
            write(raw)
            self.assertEqual(read(p)["visits"][0]["feeling"],"pleasant")
            (p/FILES[2]).write_bytes(b"{}")
            with self.assertRaises(ValueError):
                read(p)
            lines = raw.splitlines()
            lines[0] = json.dumps(dict(json.loads(lines[0]),notes="positive")).encode()
            write(b"\n".join(lines)+b"\n")
            with self.assertRaisesRegex(ValueError,"metadata"):
                read(p)

    def test_original_A_budget_and_conflict_abstention(self):
        first = "R"*192
        idx = allocation(first,"42","A",None)[2]
        trace = dict(first=first,selected=idx,second="L"+"R"*63)
        self.assertEqual(merged(trace,42).count("?"),1)
        with self.assertRaises(ValueError):
            merged(dict(trace,selected=idx[:-1]),42)

    def test_binding_error_denominator_excludes_unknown(self):
        c = visit_counts(dict(object="cup",position="left",feeling=None),[0,0,1])
        self.assertEqual((c["event_correct"],c["event_correct_feeling_answered"],c["either_abstain"]),(1,0,1))
        c.update(visit_counts(dict(object="cup",position="left",feeling="unpleasant"),[0,0,1]))
        self.assertEqual((c["event_correct_feeling_wrong"],c["event_correct_feeling_answered"]),(1,1))
        self.assertFalse(error_gates(c)["binding_error_limit"])
        self.assertTrue(error_gates(dict(c,event_correct_feeling_answered=10))["binding_error_limit"])

    def test_shuffle_gate_requires_actual_directional_flips(self):
        c = comparison("unpleasant","pleasant",0,1)
        self.assertTrue(all(shuffle_gates(c).values()))
        c = comparison("pleasant","pleasant",0,1)
        self.assertFalse(shuffle_gates(c)["follows_new"])
        self.assertFalse(shuffle_gates(comparison(None,None,0,1))["overlap"])
