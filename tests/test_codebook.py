import unittest
from unittest.mock import patch

from engram.codebook_reader import archive_tag, first_map, groups, read, remap, routing, suspicion
from engram.probe_reader import IDS, PROBES, allocation, bound_session, compact_answers
from tools.codebook_score import pattern


def bank(session, ids, codes, pin):
    rows = []
    for trial, code in zip(ids, codes):
        row = dict(session_id=session, source="synthetic_fixture", trial_id=trial, subject_id="synthetic",
                   delivery_status={"L":"delivered", "R":"delivered", "x":"retry", "-":"unknown"}[code])
        if code in "LR":
            row["action"] = "left" if code == "L" else "right"
        rows.append(row)
    return dict(events=rows[::-1], archive_sha256=pin, other_source_packets={})


class CodebookTests(unittest.TestCase):
    def test_balanced_and_reversible_per_field_class(self):
        mask = first_map("77")
        self.assertEqual(mask, first_map("77"))
        self.assertNotEqual(mask, first_map("78"))
        self.assertEqual([sum(mask[q::3]) for q in range(3)], [32]*3)
        text = "LRx-"*48
        physical = remap(text, range(192), mask)
        self.assertNotEqual(physical, text)
        self.assertEqual(remap(physical, range(192), mask), text)

    def test_opposite_majorities_and_both_exact_screen_boundaries(self):
        mask = [False]*96 + [True]*96
        left = "L"*36+"R"*12+"-"*48
        right = "R"*36+"L"*12+"x"*48
        self.assertEqual(suspicion(groups(left*2, mask)), "left")
        self.assertEqual(suspicion(groups(right*2, mask)), "right")
        self.assertIsNone(suspicion(groups(left+right, mask)))
        self.assertEqual(pattern(groups(left+right, mask)), "flip_left")
        self.assertIsNone(suspicion(groups(left+"L"*35+"R"*13+"-"*48, mask)))
        self.assertIsNone(suspicion(groups("L"*47+"x"*49+left, mask)))

    def test_retest_changes_relative_to_each_fields_own_first_code(self):
        unit, session = "77", "m77-abcdef012345"
        mask = first_map(unit)
        first = "R"*192
        probe = "RRRR----"
        _, reverse, chosen = allocation(first, unit, "P", probe)
        self.assertTrue(reverse)
        # All first physical R readings imply mixed semantic directions. Reproduce the same meaning.
        second = "L"*len(chosen)
        bound = bound_session(session, archive_tag(True, True), "1"*64, "2"*64)
        banks = dict(first=bank(session, IDS, first, "1"*64), probe=bank(session+"-probe", PROBES, probe, "2"*64),
                     second=bank(bound, [IDS[i] for i in chosen], second, "3"*64))
        with patch("engram.codebook_reader.consume", side_effect=banks.__getitem__):
            actual = read("D", "first", "second", "probe")
            semantic = remap(first, range(192), mask)
            self.assertEqual(actual["answers"], compact_answers(semantic, [], "", False))
            with self.assertRaisesRegex(ValueError, "evidence"):
                read("D", "first", "second")
            with self.assertRaisesRegex(ValueError, "mapping"):
                read("A", "first", "second")

    def test_content_skew_can_flip_without_purchasing_probes(self):
        mask = first_map("78")
        first = remap("L"*192, range(192), mask)
        _, counts, paid = routing(first, "78", "D")
        self.assertFalse(paid)
        self.assertEqual(pattern(counts), "flip_left")
        self.assertTrue(routing("L"*192, "78", "G")[2])
        self.assertFalse(routing("L"*192, "78", "M")[2])

    def test_competing_codes_on_retest_abstain_after_normalization(self):
        mask = first_map("79")
        first = remap("R"*192, range(192), mask)
        chosen = [mask.index(False), mask.index(True)]
        second = remap("RR", chosen, mask)
        answers = compact_answers(remap(first, range(192), mask), chosen, remap(second, chosen, mask), True)
        self.assertEqual(sum(a.count("?") for a in answers), 2)
