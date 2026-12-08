import unittest
from collections import Counter
from fractions import Fraction
from types import SimpleNamespace

from tools.narrative_order import (
    generic_score, position_baseline, select_pairs, sign_comparison, summarize,
)


class NarrativeOrderTests(unittest.TestCase):
    def test_selection_uses_membership_and_reference_spacing(self):
        source = {"amber": 0, "cedar": 5, "birch": 12, "home": 30, "could": 16}
        foil = {"amber": 15, "cedar": 5, "birch": 24, "home": 8, "could": 19}
        later = list(source) + ["birch"]
        reference, chosen = select_pairs("example", source, foil, ["home"], Counter(later))
        self.assertEqual(reference, {"conflict", "consensus"})
        self.assertEqual(chosen, {"conflict": ("amber", "cedar")})
        self.assertEqual(select_pairs("example", source, foil, ["home"], Counter(reversed(later))),
                         (reference, chosen))
        self.assertEqual(select_pairs("example", foil, source, ["home"], Counter(later)),
                         (reference, chosen))
        self.assertFalse(select_pairs("example", {"amber": 0, "cedar": 4}, foil, [],
                                      Counter(later))[0])

    def test_baseline_requires_three_authors_and_weights_each_equally(self):
        cases = [SimpleNamespace(original={"WorkerId": author, "story": story})
                 for author, story in [("a", "amber cedar"), ("a", "amber cedar"),
                                       ("b", "cedar amber"), ("c", "amber birch")]]
        baseline = position_baseline(cases)
        self.assertEqual(baseline, {"amber": Fraction(1, 3)})
        self.assertEqual(generic_score("cedar", "amber", baseline, False), Fraction(1, 2))
        self.assertEqual(generic_score("cedar", "amber", {"cedar": 0, "amber": 1}, True), 1)

    def test_equal_author_weights_and_ties(self):
        r = summarize([("x", 1, 1), ("x", 1, 1), ("y", 0, Fraction(1, 2))])
        self.assertEqual(r["initial_author_mean"], 0.5)
        self.assertEqual(r["initial_vs_generic"]["mean_difference"], -0.25)
        self.assertEqual(r["initial_vs_generic"]["ties"], 1)
        self.assertEqual(sign_comparison([1, 1, 0])["one_sided_p"], 0.25)
        self.assertEqual(summarize([])["initial_vs_half"]["one_sided_p"], 1.0)
