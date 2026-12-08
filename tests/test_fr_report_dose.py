import unittest

import numpy as np

from tools.fr_report_dose import paired_credit, score_sizes, split_lists
from tools.repfr_report_inventory import report_pairs


class IndependentReportDose(unittest.TestCase):
    def test_single_exposure_outcome_and_legacy_default(self):
        b=dict(words=["CAT","FAN","DOG"],times=[0.,2.,4.],durations=[1.]*3)
        reports=[("REC_START",8.,""),("REC_WORD",9.,"CAT"),("REC_END",10.,"")]
        self.assertIn((2,0),list(report_pairs(b,reports,set(),presentations=1)))
        self.assertFalse(list(report_pairs(b,reports,set())))

    def test_training_groups_do_not_change_the_held_set(self):
        records=[]
        for n in range(16):
            a,b=f"a{n}",f"b{n}"
            i,j=(1,2) if n%2 else (2,1)
            option=(str(n),(a,b),[0,n,i,j])
            records.append((float(n*10),n,n*10+5,[a,b],[option]))
        result=split_lists(records)
        self.assertEqual(len(result["train"]),8)
        self.assertEqual(len(result["test"]),8)
        for side in result.values():
            self.assertEqual(sum(i<j for _,_,i,j in side),len(side)//2)
        self.assertLess(max(q[1] for q in result["train"]),min(q[1] for q in result["test"]))
        self.assertIsNone(split_lists(records[:11]))

    def test_average_fits_not_average_margins(self):
        raw=np.array([[0.,0.,0.,0.],[100.,-1.,-1.,-1.]])
        self.assertEqual(paired_credit(raw,[(0,1)]),.25)
        tie=np.array([2.,2.])
        self.assertEqual(paired_credit(tie,[(1,0)]),.5)

    def test_nested_fit_counts_and_order_invariance(self):
        rng=np.random.default_rng(42)
        x=rng.normal(size=(8,2,2,4,5))
        y=rng.normal(size=(6,2,4,5))
        a=score_sizes(x,y)
        b=score_sizes(x,y[::-1])
        for key,width in (("2",4),("4",6)):
            self.assertEqual(np.shape(a[key]),(6,width))
            np.testing.assert_allclose(a[key],b[key][::-1])
