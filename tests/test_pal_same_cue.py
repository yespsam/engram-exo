import unittest

import numpy as np

from tools import pal_same_cue as study
from tools import pal_same_cue_signal as signal


def trial(s, n, cue, said):
    return study.Report(s,n,0,cue,"expected",said,100,600,1_000_000,("expected",cue))


class SameCueTests(unittest.TestCase):
    def test_templates_exclude_test_lists_and_same_cue(self):
        a,b = trial(0,1,"cue","A"),trial(1,1,"cue","B")
        leaks = [trial(0,1,"other","A"),trial(0,3,"cue","B")]
        rows = [a,b,*leaks,trial(2,1,"x","A"),trial(2,2,"y","B")]
        leads = {("P",s):[("L","SEEG","uV","bipolar")] for s in range(3)}
        plans,_ = study.make_plan({"P":rows},leads)
        first = plans["all"][0]
        self.assertEqual(first["reference_session"],2)
        self.assertEqual(first["refs"],[[[2,1,0]],[[2,2,0]]])
        self.assertEqual(study.contextual_margin(a,b),(0,0))
        self.assertEqual(len(plans["same_partner_tied"]),1)

    def test_assignment_flips_with_test_order(self):
        keys = [(0,i,0) for i in range(1,7)]
        A = [3.,1.,-2.]
        B = [-1.,2.,3.]
        data = np.array([A,B,A,B,[.4,.6,-.2],[.1,-.2,.3]]).reshape(6,1,3)
        bank = dict(keys=keys,index={k:i for i,k in enumerate(keys)},values=data,leads=[("contact",)])
        e = dict(tests=keys[:2],refs=[[keys[2]],[keys[3]]],reference_session=0)
        self.assertEqual(signal.assign(e,{0:bank}),1)
        e["tests"] = e["tests"][::-1]
        self.assertEqual(signal.assign(e,{0:bank}),-1)
