import unittest
from collections import Counter

from tools.fr_order import parse_list
from tools.fr_within_order import LANG, candidates, category, choose, omit_repeated, relaxed_list


def observation(reversed_order=False, repeated=False, pool="wordpool_EN.txt"):
    positions = {"A": (5, 15), "B": (1, 10)} if reversed_order else {"A": (1, 10), "B": (5, 15)}
    return pool, positions, Counter(A=1, B=2 if repeated else 1)


class WithinOrderTests(unittest.TestCase):
    def test_eligibility_requires_different_sessions_and_same_language(self):
        data = {(0, 1): observation(), (0, 2): observation(True),
                (1, 1): observation(True, True), (2, 1): observation(pool="wordpool_SP.txt")}
        exposed, once, trials = candidates(data)
        self.assertEqual((exposed, once), (1, 0))
        self.assertEqual(trials, [[0, 1, 1, 1, "A", "B", True]])
        self.assertEqual(choose("person", trials), trials[0])
        self.assertEqual(candidates(dict(reversed(list(data.items())))), (exposed, once, trials))
        data[(1, 1)][2].pop("B")
        self.assertEqual(candidates(data), (1, 0, []))

    def test_first_mention_and_incomplete_list(self):
        def event(kind, onset, item="", position=0):
            return dict(trial_type=kind, onset=str(onset), item_name=item, serialpos=str(position),
                        stim_file="wordpools/wordpool_SP.txt")
        rows = [event("WORD", i, w, i) for i, w in enumerate("ABCDEFGHIJKL", 1)]
        rows += [event("REC_START", 20), event("REC_END", 60), event("REC_WORD", 35, "A"),
                 event("REC_WORD", 30, "B"), event("REC_WORD", 25, "A"), event("REC_WORD", 19, "B")]
        self.assertEqual(parse_list(rows, True, allowed_pools=LANG, first_mentions=True)[0], {"A":25,"B":30})
        self.assertEqual(parse_list(rows, True, allowed_pools=LANG)[0], {"B":30})
        short = rows[1:]
        self.assertEqual(parse_list(short, False, allowed_pools=LANG)[1], "positions")
        self.assertNotIn("A", relaxed_list(short)[1])

    def test_repeated_list_filter_applies_only_to_that_person_and_session(self):
        one = [0, 1, 1, 1, "A", "B", True]
        two = [0, 2, 2, 1, "A", "C", True]
        plan = {"all_trials": {"x": [one, two], "y": [one]}}
        filtered = omit_repeated(plan, {("x", 1, 1), ("y", 0, 1)})
        self.assertEqual(filtered, {"all_trials": {"x": [two]}, "selected": {"x": two}})

    def test_follow_reverse_fixed_and_tied(self):
        row = [0, 1, 1, 2, "A", "B", False]
        for first, second, outcome in [(4,1,"follows_both"), (1,4,"reverses_both"),
                                        (1,1,"unchanged"), (3,1,"unresolved")]:
            reports = {(0,1): {"A":first, "B":3}, (1,2): {"A":second, "B":3}}
            self.assertEqual(category(row, reports), outcome)
