import unittest
from collections import defaultdict

import numpy as np

from tools import pal_crossword as ex


class CrossSessionWordTests(unittest.TestCase):
    def test_filters_cued_words_old_position_and_every_current_partner(self):
        pairs = [("A","B"),("C","D"),("E","F")]
        refs = defaultdict(list, A=[(1,2,"X")],
                           C=[(1,1,"X"),(2,0,"D"),(3,0,"E"),(4,0,"A"),(5,0,"X")],
                           D=[(6,2,"Y")])
        candidates = ex.options(pairs,0,refs)
        self.assertEqual([(c.word,c.occurrences) for c in candidates],[("C",[(5,0)]),("D",[(6,2)])])

    def test_channel_alignment_uses_identity_including_reference_and_order(self):
        a,b,c = [(name,"SEEG","V","bipolar") for name in ("A","B","C")]
        other = ("B","SEEG","V","monopolar")
        self.assertEqual(ex.align([a,b,c],[c,other,a]),([0,2],[2,0]))

    def test_clock_uses_cue_side_to_break_only_first_place_ties(self):
        candidates = [ex.Candidate("A",0,0,[]),ex.Candidate("B",0,1,[]),ex.Candidate("C",2,1,[])]
        t = ex.Item(1,0,0,0,"A",candidates,[])
        prior = np.array([[[.7,.1,.2]]])
        np.testing.assert_array_equal(ex.clock_choices(t,prior),[0.,1.,0.])
        self.assertEqual(ex.partner_index(t),1)

    def test_repetitions_share_one_word_weight_and_missing_controls_stay_missing(self):
        groups = {"p":[("W",{"n":1,"c":.5}),("W",{"n":1,"c":.5}),("X",{"n":0,"c":.5})],
                  "q":[("Z",{"n":1})]}
        r = ex.summarize(groups,"n","c")
        self.assertEqual((r["trials"],r["people"],r["person_words"]),(3,1,2))
        self.assertEqual(r["balanced"],.5)
