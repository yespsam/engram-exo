import unittest

from tools.game_save import encode
from tools.narrative_handoff import SCHEMA, build_cases, read_pair


class NarrativeHandoffTest(unittest.TestCase):
    def test_mask_and_swapped_positions(self):
        blob = encode(dict(schema=SCHEMA, candidates=["topic market", "topic river"]))
        reply = read_pair(blob, "topic river", "topic", "person")
        self.assertEqual((reply["masked"], reply["swapped"]), (1, 0))
        self.assertEqual(reply["overlap"], [0, 1])
        self.assertIsNone(reply["unrelated"])
        self.assertIsNone(read_pair(blob, "topic", "topic", "person")["masked"])

    def test_pairing_uses_author_and_exact_prompt(self):
        def row(id_, kind, author, summary, pair=""):
            return dict(AssignmentId=id_, WorkerId=author, memType=kind, summary=summary, story=id_,
                        recAgnPairId=pair if kind == "retold" else "",
                        recImgPairId=pair if kind == "imagined" else "")
        rows = [row("o1", "recalled", "p1", "school"), row("o2", "recalled", "p1", "holiday"),
                row("r0", "retold", "p2", "school", "o1"), row("r1", "retold", "p1", "school", "o1"),
                row("f0", "imagined", "p1", "school", "o1"), row("f1", "imagined", "p2", "other", "o1"),
                row("f2", "imagined", "p3", "school", "o1"), row("f3", "imagined", "p4", "school", "o1")]
        cases, selection = build_cases(list(reversed(rows)))
        self.assertEqual(selection["triplets"], 1)
        self.assertEqual([r["AssignmentId"] for r in (cases[0].later, cases[0].imagined, cases[0].other_event)],
                         ["r1", "f2", "o2"])
