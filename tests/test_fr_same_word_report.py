import unittest

import numpy as np

from tools.fr_neural_wave import Unusable
from tools.fr_same_word_control_inventory import directions
from tools.fr_same_word_report import evaluate, pooled, usable_groups
from tools.fr_same_word_report_inventory import candidates


class SameWordReport(unittest.TestCase):
    def test_both_lists_must_differ_and_position_must_match(self):
        a={"A":(1,3,1.,"en",1),"B":(2,8,1.,"en",0),"C":(1,5,1.,"en",0),"D":(1,1,1.,"en",1)}
        b={"A":(1,3,1.,"en",0),"B":(2,8,1.,"en",1),"C":(3,5,1.,"en",1),"D":(4,2,1.,"en",0)}
        self.assertEqual(candidates(a,b),(3,[("B","A")]))
        b["B"]=(1,8,1.,"en",1)
        self.assertEqual(candidates(a,b),(3,[]))

    def test_bidirectional_vocabulary_filter_removes_complete_groups(self):
        x=np.ones((2,2,2,3,5))
        bank=[[({"safe"},{"safe","held"},2*x),({"other"},{"other"},3*x),({"ok"},{"ok"},x)] for _ in range(10)]
        y,n=usable_groups(bank,{"held"},{"held","other"})
        self.assertEqual((len(y),n),(20,10))
        np.testing.assert_array_equal(y,np.ones_like(y))
        with self.assertRaises(Unusable):
            usable_groups(bank[:-1],{"held"},{"held","other"})

    def test_stable_control_must_keep_its_report_and_use_separate_lists(self):
        a={"TARGET":(1,2,1.,"en",0),"CONTROL":(2,4,1.,"en",1)}
        b={"TARGET":(3,2,1.,"en",1),"CONTROL":(4,4,1.,"en",1)}
        self.assertEqual(directions(a,b),(True,{0}))
        self.assertEqual(directions(b,a),(True,{1}))
        b["CONTROL"]=(3,4,1.,"en",1)
        self.assertEqual(directions(a,b),(True,set()))
        b["CONTROL"]=(4,4,1.,"en",0)
        self.assertEqual(directions(a,b),(True,set()))

    def test_quartiles_use_only_channel_axis(self):
        x=np.arange(2*2*7*5).reshape(2,2,7,5)
        self.assertEqual(pooled(x).shape,(2,2,3,5))
        np.testing.assert_array_equal(pooled(x),pooled(x[:,:,::-1,:]))
        np.testing.assert_array_equal(pooled(x)[:,:,1,:],x[:,:,3,:])

    def test_joint_choice_cancels_session_offset_and_people_have_equal_weight(self):
        qs=[dict(person=p,answers=[0,1]) for p in ("a","a","b")]
        def row(i,delta):
            scores=np.zeros((2,2,4))
            scores[1,:,0]=delta
            return dict(index=i,status="usable",scores=scores.tolist())
        ledger=dict(targets=[dict(person="a",rows=[row(0,[25,26]),row(1,[-9,-8])]),
                             dict(person="b",rows=[row(2,[2,1])])])
        result=evaluate(dict(targets=qs),ledger)
        self.assertEqual(result["methods"]["post"]["credit"],2.)
        self.assertEqual(result["methods"]["post"]["mean"],.5)
        self.assertEqual(result["methods"]["word_post"]["credit"],3.)
        self.assertEqual(result["methods"]["pre"]["credit"],1.5)
        self.assertFalse(result["gate"])
        ledger["targets"][0]["rows"].pop()
        with self.assertRaises(ValueError):
            evaluate(dict(targets=qs),ledger)
