import unittest

import numpy as np

from tools.fr_stable_control import choose, credits, evaluate


class StableControl(unittest.TestCase):
    def test_balance_and_determinism(self):
        def q(p,s):
            return dict(person=p,late=s,sessions=[0,1],words=["CAT","DOG"],target=0)
        options={p:{s:[q(p,s)] for s in d} for p,d in (("a",[0]),("b",[0,1]),("c",[0,1]),("d",[1]))}
        rows=choose(options)
        self.assertEqual(sum(r["late"] for r in rows),2)
        self.assertEqual(rows,choose(dict(reversed(list(options.items())))))
        with self.assertRaises(ValueError):
            choose({"a":{0:[q("a",0)]},"b":{0:[q("b",0)]}})

    def test_offset_and_swapped_target(self):
        x=np.zeros((2,2,4))
        x[1,:,0]=[9,7]
        x[1,:,1]=[4,4]
        for z,j in ((x,1),(x[:,::-1,:],0)):
            out=credits(z,dict(target=j,late=0))
            self.assertEqual((out["post"],out["pre"],out["raw_post"]),(1.,.5,0.))
        x[1,:,:2]+=50
        self.assertEqual(credits(x,dict(target=1,late=0))["post"],1.)

    def test_missing_or_duplicate_person(self):
        q=dict(person="A",late=0,target=1,stable=0)
        with self.assertRaises(ValueError):
            evaluate(dict(targets=[q,q]),dict(targets=[]))
