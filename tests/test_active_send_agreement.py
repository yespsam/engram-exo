import unittest

import numpy as np

from tools.active_send_agreement import split_flashes, summarize


class AgreementTests(unittest.TestCase):
    def test_balanced_disjoint_flash_groups(self):
        stim = np.zeros((2,4000),dtype=int)
        for j,side in enumerate([0,0,1,1,0,1,1,0,0,1]):
            stim[side,100+j*200:110+j*200] = 1
        times,sign,(all_flashes,early,late) = split_flashes(stim,4000)
        self.assertEqual(len(all_flashes),10)
        self.assertEqual(set(early)&set(late),set())
        for group in (early,late):
            self.assertEqual(len(group),4)
            self.assertEqual(sign[group].sum(),0)
        self.assertEqual(len(times),10)

    def test_keeps_deferred_questions_in_attempt_denominator(self):
        rows = [dict(id="1",ten=0,first=1,last=1,delivered=1),
                dict(id="2",ten=1,first=0,last=1,delivered=None),
                dict(id="3",ten=1,first=0,last=0,delivered=0)]
        key = {"1":1,"2":1,"3":1}
        r = summarize(rows,key)
        self.assertEqual((r["attempts"],r["delivered"],r["retry"],r["wrong_delivery"]),(3,2,1,1))
        self.assertEqual(r["correct_given_delivered"],.5)
        self.assertEqual(r["ten_correct_on_delivered"],1)
        rows[1]["delivered"] = 0
        with self.assertRaisesRegex(ValueError,"Delivery"):
            summarize(rows,key)
