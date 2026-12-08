import unittest

import numpy as np

from tools.fr_neural_wave import Unusable
from tools.fr_visible import credit, question, select_balanced, unique_occurrences


class VisibleWordTests(unittest.TestCase):
    def test_matched_positions_and_balanced_list_order(self):
        old = {w:(i,i//3,"EN") for w,i in zip("abcd",(3,4,6,7))}
        new = {w:(i,j,"EN") for w,i,j in zip("abcd",(2,5,8,4),(9,9,11,11))}
        items = select_balanced("person",old,new)
        self.assertEqual(len(items),2)
        self.assertEqual([i["answers"] for i in items],[[0,1],[1,0]])
        for i in items:
            for name in ("source","query"):
                self.assertEqual(i[name][0][1],i[name][1][1])
        new["c"]=(8,11,"SP")
        self.assertEqual(select_balanced("person",old,new),[])

    def test_occurrences_and_old_word_exclusion(self):
        lists={1:{"words":["A","B"],"language":"EN"},2:{"words":["B","C"],"language":"EN"}}
        self.assertEqual(unique_occurrences(lists,set(),{"A"}),{"C":(2,2,"EN")})
        self.assertIn("B",unique_occurrences(lists,{1},set()))

    def test_channel_order_permutation_and_blind_scores(self):
        rng=np.random.default_rng(71)
        data=rng.normal(size=(2,6,5))
        src=({i:i for i in range(6)},data,[])
        order=[4,0,5,1,3,2]
        target=({i:j for j,i in enumerate(order)},data[::-1,order,:],data[:,order,:])
        result=question(src,target)
        self.assertEqual(credit(result["post"],[1,0]),(1.,1.))
        self.assertEqual(credit(result["pre"],[1,0]),(0.,0.))
        self.assertEqual(credit([[0,0],[0,0]],[0,1]),(.5,.5))
        with self.assertRaises(Unusable):
            question(src,({i:i for i in range(3)},data,data))
