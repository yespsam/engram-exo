import itertools
import unittest

import numpy as np

from tools.peers_recall_blind import profiles, similarity_gap, study_rows
from tools.peers_recall_blind_score import score, swap_p


class BlindRecallTests(unittest.TestCase):
    def test_study_projection_drops_utterance_payload_before_decoding(self):
        raw = (b"onset\tduration\ttrial_type\tsample\titem_name\n1\t0\tWORD\t500\tWORD_A\n"
               b"2\t0\tREC_START\t1000\tNA\n3\t0\tREC_WORD\t1500\t\xff\n")
        self.assertEqual([r["trial_type"] for r in study_rows(raw)],["WORD","REC_START"])

    def test_candidate_swap_flips_neural_gap_and_common_reference_cancels(self):
        rng = np.random.default_rng(4)
        a,b = rng.normal(size=(2,12,250))
        convert = lambda x:{str(i):v for i,v in enumerate(x)}
        x,y = convert(a),convert(b)
        forward = similarity_gap([x,y,y],500)
        self.assertGreater(forward,0)
        self.assertAlmostEqual(forward,-similarity_gap([y,x,y],500))
        np.testing.assert_allclose(profiles(a,500),profiles(a+rng.normal(size=250),500),atol=1e-12)

    def test_exact_person_swap_and_changes(self):
        ds = [2,-1,1,0]
        brute = sum(sum(s*d for d,s in zip(ds,sign))>=sum(ds) for sign in itertools.product((-1,1),repeat=4))/16
        self.assertEqual(swap_p(ds),brute)
        rows = [dict(id=str(i),person=i//2,behavior=a,combined=b)
                for i,(a,b) in enumerate([(0,1),(1,1),(1,0),(0,0)])]
        v = score(rows,dict.fromkeys([r["id"] for r in rows],1))
        self.assertEqual(v["net_questions"],0)
        self.assertEqual(set(v["paired_counts"].values()),{1})
