import unittest

import numpy as np

from tools import pal_single as study


def probe(n,j,pos,word,partner,delay=1_500_000):
    return study.Probe(n,j,pos,0,word,partner,100,delay)


class SingleCueTests(unittest.TestCase):
    def test_all_list_words_face_the_same_history_requirements(self):
        old = [probe(1,0,4,"A","X"),probe(2,2,0,"A","Y"),
               probe(3,1,3,"A","C"),probe(4,3,3,"A","Z"),probe(5,2,4,"C","Y")]
        rows = [probe(9,0,0,"A","B"),probe(9,0,1,"C","D")]
        lists = {9:[("A","B"),("C","D")]}
        items,_ = study.make_items(old,rows,lists)
        self.assertEqual([v for _,v in items],[{"A":[3],"C":[4]}]*2)

    def test_pairing_excludes_shared_context_and_reuses_no_trial(self):
        old = [probe(1,2,3,"CAT","X"),probe(2,2,3,"CAT","N"),
               probe(3,3,4,"DOG","Y"),probe(4,4,2,"FOX","Z")]
        new = [probe(9,0,0,"CAT","K"),probe(10,0,0,"DOG","N",1_502_000),
               probe(11,0,0,"FOX","P",1_510_000)]
        lists = {t.number:[(t.word,t.partner)] for t in new}
        items = [(0,{"CAT":[0,1]}),(1,{"DOG":[2]}),(2,{"FOX":[3]})]
        self.assertEqual(study.match_pairs(old,new,items,lists),[(0,1,[0],[2])])
        self.assertEqual(study.match_pairs(old,[new[0],probe(10,1,0,"DOG","N")],items[:2],lists),[])

    def test_encoding_alignment_reorders_channels_and_drops_constant_features(self):
        a = np.array([[[1, 2], [1, 1]], [[2, 2], [2, 3]], [[3, 2], [4, 2]]])
        b = a[:,::-1].copy()
        old,new = study.standardized([a,b],([0,1],[1,0]))
        np.testing.assert_allclose(old,new)
        self.assertEqual(old.shape,(3,3))

    def test_detects_reset_across_missing_clock_markers(self):
        def row(t, sample):
            return dict(trial_type="TEST_PROBE",list="1",onset=str(t),sample=str(sample))
        study.verify_clock([row(10,1000),row(11,-1),row(12,1200)])
        with self.assertRaises(study.AmbiguousClock):
            study.verify_clock([row(10,1000),row(11,-1),row(12,200)])

    def test_time_bins_keep_a_brief_voltage_change(self):
        # Equal overall amplitudes with different temporal order remain distinguishable.
        training = np.array([[1.,4.,2.,3.],[4.,1.,3.,2.]])
        scores = study.template_scores(training,training[::-1],[[0],[1]])
        np.testing.assert_array_equal(scores.argmax(axis=1),[1,0])
