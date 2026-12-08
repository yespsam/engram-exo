import json
import unittest

import numpy as np

from tools.fr_neural_wave import Unusable
from tools.fr_three import blocks_for, compare_patterns, evaluate
from tools.fr_visible import credit


class ThirdVisitTests(unittest.TestCase):
    def test_queries_are_position_matched_and_both_order_rules_balance(self):
        a = {w:(n,1,"EN") for w,n in zip("abcd",(1,2,3,4))}
        b = {w:(n,4,"EN") for w,n in zip("abcd",(5,6,8,7))}
        c = {w:(n,pos,"EN") for w,n,pos in zip("abcd",(1,2,4,3),(2,2,8,8))}
        self.assertEqual(blocks_for("p",(0,1,2),[a,b,c]),[])
        b["c"],b["d"] = (7,4,"EN"),(8,4,"EN")
        blocks = blocks_for("p",(0,1,2),[a,b,c])
        self.assertEqual(len(blocks),1)
        for j in (0,1):
            orientations=[]
            for row in blocks[0]:
                self.assertEqual(row["slots"][2][0][1],row["slots"][2][1][1])
                k = row["answers"][0]
                orientations.append(k if j==0 else row["align_second"][k])
            self.assertEqual(sorted(orientations),[0,1])

    def test_second_alignment_and_channel_matching(self):
        rng = np.random.default_rng(74)
        x = rng.normal(size=(2,6,5))
        y = x + .3*rng.normal(size=x.shape)
        ix = [4,1,0,2,5,3]
        a = ({k:k for k in range(6)},x,[])
        b = ({k:i for i,k in enumerate(ix)},y[::-1,ix,:],[])
        c = (a[0],x[::-1],y)
        result = compare_patterns([a,b,c],[1,0])
        for name in ("first","second","combined"):
            self.assertEqual(credit(result[name],[1,0])[0],1)
        self.assertEqual(credit(result["pre"],[1,0])[0],0)
        self.assertNotEqual(result["wrong_word"],result["combined"])
        with self.assertRaises(Unusable):
            compare_patterns([a,b,({0:0},x,y)],[1,0])

    def test_results_weight_people_equally(self):
        yes = [[1,0],[0,1]]
        no = [[0,1],[1,0]]
        def trial(y):
            return dict(first=no,second=yes,combined=y,wrong_word=no,pre=no)
        def blocks(k):
            return dict(blocks=[[{"answers":[0,1]}]*2 for _ in range(k)])
        def data(k, y):
            return dict(blocks=[dict(status="usable",values=[trial(y)]*2) for _ in range(k)])
        r = evaluate({"a":blocks(3),"b":blocks(1)},{"a":data(3,yes),"b":data(1,no)})
        self.assertEqual(r["methods"]["combined"]["person_accuracy"],.5)
        self.assertEqual(r["methods"]["combined"]["correct_equivalent"],12)
        self.assertEqual(json.loads(json.dumps(r))["queries"],16)
        self.assertFalse(r["improved_over_first"])
