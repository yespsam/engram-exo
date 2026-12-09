from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from engram.probe_reader import IDS, allocation, compact_answers
from engram.screen_reader import needs_probe, read_screened
from tools.probe_design import pack
from tools.screen_score import skewed_reference, verify_scene


class ScreenEpisodeTests(unittest.TestCase):
    def test_screen_requires_enough_deliveries_and_three_to_one_majority(self):
        for first, choice in (("R"*72+"L"*24+"x"*96, True), ("L"*72+"R"*24+"-"*96, True),
                              ("R"*71+"L"*25+"x"*96, False), ("R"*95+"-"*97, False), ("x-"*96, False)):
            self.assertEqual(needs_probe(first), choice)
            self.assertEqual(needs_probe(first[::-1]), choice)
        for broken in ("R"*191, "?"*192):
            with self.assertRaises(ValueError):
                needs_probe(broken)

    def test_screened_reader_rejects_missing_or_unbought_probe_before_reading_retest(self):
        for paid, supplied in ((False, Path("extra")), (True, None)):
            with patch("engram.screen_reader.route", return_value={"paid": paid}), patch("engram.screen_reader.read") as read:
                with self.assertRaisesRegex(ValueError, "evidence"):
                    read_screened(Path("first"), Path("second"), supplied)
                read.assert_not_called()

    def test_choice_is_written_before_probes_and_chosen_branch_goes_first(self):
        from tools.screen_episodes import send_scene
        for first, wanted in (("LR"*96, ["first","choice","A","probe","P"]),
                              ("R"*192, ["first","choice","probe","P","A"])):
            calls = []
            def transmit(base, session, ids, bits, indices, seed, stream, condition, cal):
                calls.append(base.name)
                return first if stream == 1 else ("LRRLRLLR" if stream == 3 else "R"*len(ids))
            choice = dict(paid=needs_probe(first), first_sha="a"*64)
            with patch("tools.screen_episodes.transmit", side_effect=transmit), patch("tools.screen_episodes.route", return_value=choice), \
                 patch("tools.screen_episodes.digest", return_value="b"*64), patch("tools.screen_episodes.save", side_effect=lambda *_: calls.append("choice")):
                send_scene(Path("bank"), "unit", [1]*len(IDS), 73, "baseline", [])
            self.assertEqual(calls, wanted)

    def test_content_controls_are_mirrored_in_actual_payload(self):
        from tools.screen_episodes import skewed_histories
        left_bits, left = skewed_histories(73, 0)
        right_bits, right = skewed_histories(73, 1)
        self.assertEqual([1 - b for b in left_bits], right_bits)
        for bit, rows, side in ((left_bits, left, "left"), (right_bits, right, "right")):
            ref = {role: [pack(r[role]) for r in rows] for role in ("old","world")}
            skewed_reference(ref, side)
            self.assertTrue(all(sum(bit[k::3]) == (16 if side == "left" else 48) for k in range(3)))
            ref["old"][0] = "ZZZ"
            with self.assertRaises(ValueError):
                skewed_reference(ref, side)

    def test_ledger_rejects_fabricated_skipped_route_answers_and_free_probes(self):
        first, session, seed = "LR"*96, "u73-a", 73
        row = {}
        for arm, probes in (("A", None), ("P", "LRRLRLLR")):
            flag, reverse, chosen = allocation(first, str(seed), arm, probes)
            second = "R"*len(chosen)
            row[arm] = dict(id=session+"-"+arm, first=first, second=second, probe=probes, retests=chosen,
                            flag=flag, reverse=reverse, answers=compact_answers(first, chosen, second, reverse),
                            first_sha="1"*64, second_sha="2"*64, probe_sha="3"*64 if probes else None)
        row["dispatch"] = dict(session=session, first_sha="1"*64, paid=False)
        row["G"] = dict(path="A", first_sha="1"*64, second_sha="2"*64, probe_sha=None, flag=None,
                        content_retests=64, probes_used=0, answers=row["A"]["answers"][:])
        verify_scene(session, seed, row)
        for key,value in (("path","P"), ("probe_sha","3"*64), ("probes_used",8), ("answers",["???"]*64)):
            changed = deepcopy(row)
            changed["G"][key] = value
            with self.assertRaises(ValueError):
                verify_scene(session, seed, changed)
