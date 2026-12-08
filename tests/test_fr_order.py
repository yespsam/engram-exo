import json
import unittest

from tools.fr_order import cohort, match, parse_list, score


def event(kind, time, word="", pos=0):
    return dict(trial_type=kind, onset=str(time), item_name=word, serialpos=str(pos),
                stim_file="wordpools/wordpool_EN.txt")


def events(invert=False):
    words = list("ABCDEFGHIJKL")
    if invert:
        words[4], words[8] = words[8], words[4]
    return ([event("WORD", i, word, i) for i, word in enumerate(words, 1)]
            + [event("REC_START", 20), event("REC_END", 60), event("REC_WORD", 25, "E"),
               event("REC_WORD", 35, "I"), event("REC_WORD", 70, "I"),
               event("REC_WORD", 30, "elsewhere")])


class OppositeOrderTests(unittest.TestCase):
    def test_blind_parser_ignores_response_order_and_intrusions(self):
        rows = events()
        original, reason = parse_list(rows, False)
        self.assertIsNone(reason)
        rows[14]["onset"], rows[15]["onset"] = rows[15]["onset"], rows[14]["onset"]
        self.assertEqual(parse_list(rows, False)[0], original)
        self.assertEqual(original.counts, {"E": 1, "I": 1})
        rows.append(event("REC_WORD", 40, "E"))
        self.assertEqual(parse_list(rows, True)[0], {"I": 25})
        rows[2]["onset"] = "1"
        self.assertEqual(parse_list(rows, False)[1], "event_order")

    def test_matching_and_response_scores(self):
        participants = [str(i) for i in range(50) if cohort(str(i)) == "primary"][:4]
        dataset, answers = {}, {}
        for i, person in enumerate(participants):
            rows = events(bool(i % 2))
            dataset[person, 1] = parse_list(rows, False)[0]
            answers[person, 1] = parse_list(rows, True)[0]
        plan, coverage = match(dataset, "primary")
        self.assertEqual(coverage["candidate_combinations"], 4)
        self.assertEqual(len(plan), 1)  # One use of this word pair.
        self.assertEqual(plan, match(dict(reversed(list(dataset.items()))), "primary")[0])
        report = score(plan, answers)
        self.assertEqual(report["all"]["one_follows"], 1)
        self.assertEqual(report["same_slots"], report["interior_only"])
        self.assertEqual(report["same_slots"]["accuracy"], 0.5)
        q, index, _ = plan[0]["reverse"]
        answers[q, index] = {"I": 25, "E": 35}
        self.assertEqual(score(plan, answers)["all"]["both_follow"], 1)
        repeated = score(plan * 20, answers)
        self.assertIs(json.loads(json.dumps(repeated))["passes"], True)
        answers[q, index]["E"] = 25
        self.assertEqual(score(plan, answers)["tied_time_dyads"], 1)
        self.assertFalse(score([], {})["passes"])
