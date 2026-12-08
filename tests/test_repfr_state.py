import unittest
from collections import Counter

import numpy as np

from tools.repfr_state import balanced_pairs, decisions, evaluate, pair_options


class RepetitionState(unittest.TestCase):
    def test_cycle_balances_each_list_without_repeated_target_words(self):
        edges = [((3,5,"AAAA"),(7,5,"BBBB")),((7,8,"CCCC"),(9,8,"DDDD")),
                 ((9,4,"EEEE"),(3,4,"FFFF")),((9,7,"GGGG"),(3,7,"AAAA"))]
        selected = balanced_pairs(edges)
        self.assertEqual(len(selected),3)
        self.assertEqual(Counter(a[0] for a,_ in selected),Counter(b[0] for _,b in selected))
        self.assertNotIn([[9,7],[3,7]],selected)

    def test_matched_pair_requires_delayed_repeat_and_equal_length(self):
        def block(x,repeat):
            words = [f"f{n:02d}" for n in range(27)]
            for i in ([2,6,12] if repeat else [6,9,12]):
                words[i]=x
            return dict(words=words,times=[2.*n for n in range(27)],durations=[.8]*27,pool="EN")
        data = {1:block("DOG",False),2:block("CAT",True)}
        expected = ((1,6,"DOG"),(2,6,"CAT"))
        self.assertIn(expected,pair_options(data,set(),"test"))
        self.assertFalse(pair_options(data,{"CAT"},"test"))
        data[2]=block("LONG",True)
        self.assertFalse(pair_options(data,set(),"test"))

    def test_unseen_decisions_use_each_epoch_independently(self):
        rng=np.random.default_rng(471)
        training=rng.normal(size=(4,2,2,6,5))
        held=rng.normal(size=(8,2,6,5))
        scores=decisions(training,held)
        np.testing.assert_allclose(scores[::-1],decisions(training,held[::-1]))
        np.testing.assert_allclose(scores[:1],decisions(training,held[:1]))
        # Reversing first/repeat training labels reverses just those two classifiers.
        swapped=decisions(training[:,::-1],held)
        np.testing.assert_allclose(swapped[:,:2],-scores[:,:2])
        np.testing.assert_allclose(swapped[:,2:],scores[:,2:])

    def test_scores_are_joined_to_slots_and_gates_use_participants(self):
        item=dict(person="p",session=1,test=[[[2,4],[1,4]],[[1,8],[2,8]]])
        rows=[dict(person="p",session=1,status="usable",
                   scores=[[2,-2,-5,5],[-1,1,-5,5],[-3,3,-5,5],[4,-4,-5,5]])]
        result=evaluate([item],rows)
        self.assertEqual(result["methods"]["post"]["credit"],4)
        self.assertEqual(result["methods"]["pre"]["credit"],0)
        self.assertEqual(result["methods"]["onset"]["credit"],8)
        self.assertFalse(result["gate"])
