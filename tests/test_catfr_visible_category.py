import unittest

import numpy as np

from tools.catfr_category_calibration_inventory import eligible_directions
from tools.catfr_first_category import ANIMAL, TOOL
from tools.catfr_visible_category import balanced, evaluate, visit_options, word_split


class VisibleCategory(unittest.TestCase):
    def test_word_partition_is_global_and_stratified(self):
        lex={c:[f"{c}{i}" for i in range(6)] for c in ANIMAL|TOOL}
        split=word_split(lex)
        for words in lex.values():
            self.assertEqual(sum(split[w]=="test" for w in words),3)
        self.assertEqual(split,word_split({c:list(reversed(ws)) for c,ws in lex.items()}))
        lex["TOOLS"]=["x","x"]
        with self.assertRaises(ValueError):
            word_split(lex)

    def test_pairs_require_matching_position_length_duration_and_blank(self):
        def block(w,c,offset):
            return dict(words=["PEAR",w],categories=["FRUIT",c],times=[offset,offset+2],
                        samples=[round(offset*500),round((offset+2)*500)],durations=[1.,1.])
        a=block("CROW","BIRDS",1)
        b=block("FORK","KITCHENTOOLS",11)
        split={"CROW":"test","FORK":"test"}
        def options():
            return visit_options({1:a,2:b},"p",0,"test",split,set(),500)
        self.assertEqual(options()[1][1]["words"],["CROW","FORK"])
        b["categories"][0]="TOOLS"
        self.assertFalse(options())
        b["categories"][0]="FRUIT"
        b["durations"][1]=.9
        self.assertFalse(options())
        b["durations"][1]=1.
        b["durations"][0]=1.5
        self.assertFalse(options())
        b["durations"][0]=1.
        split["FORK"]="train"
        self.assertFalse(options())

    def test_chronological_balance(self):
        options={p:{d:("",dict(person=p,tool_later=d)) for d in ds}
                 for p,ds in (("a",[0]),("b",[0]),("c",[0,1]),("d",[1]),("e",[0]))}
        rows=balanced(options)
        self.assertEqual([r["tool_later"] for r in rows].count(1),2)
        self.assertEqual(len(rows),4)

    def test_threshold_and_pair_scores_are_distinct(self):
        q=dict(person="p",tool=0,tool_later=1)
        x=np.array([[2,-1,-1,1],[1,0,-1,1]])
        r=dict(person="p",status="usable",scores=x.tolist())
        out=evaluate(dict(train=[],test=[q]),dict(train=[],test=[r]))
        self.assertEqual(out["methods"]["post"]["mean"],.5)
        self.assertEqual(out["methods"]["paired_post"]["mean"],1)
        self.assertEqual(out["methods"]["onset"]["credit"],4)
        self.assertFalse(out["gate"])

    def test_calibration_requires_earlier_disjoint_lists(self):
        def visit(words):
            blocks={}
            for i,(w,c) in enumerate(words):
                t=10*i
                blocks[i]=dict(words=["PEAR",w],categories=["FRUIT",c],times=[t,t+2],
                               durations=[1.,1.],samples=[500*t,500*(t+2)])
            return blocks
        ref=[("CROW","BIRDS"),("FORK","KITCHENTOOLS")]
        held=[("DUCK","BIRDS"),("DRILL","TOOLS")]
        split={w:side for side,ws in (("train",ref),("test",held)) for w,_ in ws}
        self.assertEqual(eligible_directions(visit(ref+held),"p",0,split,500),set())
        held[1]=("RAKE","TOOLS")
        split["RAKE"]="test"
        self.assertEqual(eligible_directions(visit(ref+held),"p",0,split,500),{1})
        self.assertEqual(eligible_directions(visit(held+ref),"p",0,split,500),set())
