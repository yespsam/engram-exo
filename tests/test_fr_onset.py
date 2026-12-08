import unittest

import numpy as np

from tools.fr_onset import classify, eligible_positions, evaluate, log_profile
from tools.fr_wave_word import time_bins


class TestOnset(unittest.TestCase):
    def test_display_timing_requires_blank_and_current_word(self):
        times = [2.*i for i in range(12)]
        durations = [1.5]*12
        durations[2] = 1.6
        durations[5] = 0
        positions = eligible_positions({"times":times},durations)
        self.assertIn(3,positions)
        self.assertNotIn(4,positions)
        self.assertNotIn(6,positions)
        self.assertNotIn(7,positions)
        self.assertNotIn(1,positions)
        self.assertNotIn(12,positions)

    def test_profile_independent_of_offset_and_gain(self):
        rng = np.random.default_rng(1)
        data = rng.normal(size=(2,4,200))
        got = log_profile(data,500)
        np.testing.assert_allclose(got,log_profile(data*3+155,500),atol=1e-12)
        np.testing.assert_allclose(got.mean(axis=-1),0,atol=1e-12)

    def test_classification_does_not_use_other_held_examples(self):
        training = np.array([[[[0.]],[[2.]]],[[[1.]],[[3.]]]])
        held = np.array([[[[0.]],[[3.]],[[100.]],[[1.5]]]])
        model_scores = classify(training,held)
        np.testing.assert_allclose(model_scores,[[ -12.,12.,788.,0.]])
        np.testing.assert_allclose(model_scores[:,:1],classify(training,held[:,:1]))

    def test_paired_ranking_is_not_single_epoch_accuracy(self):
        row = dict(status="usable",scores=[[10.,11.,12.,13.]]*8)
        result = evaluate([row]*20)
        self.assertEqual(result["real"]["mean"],.5)
        self.assertEqual(result["paired"]["mean"],1)
        self.assertFalse(result["gate"])

    def test_wave_bins_preserve_last_sample_at_fractional_rate(self):
        rate = 512
        probe = np.tile(np.arange(256),(2,1))
        base = np.ones((2,256))
        expect = [probe[0,round(i*.01*rate):round((i+1)*.01*rate)].mean()-1 for i in range(50)]
        np.testing.assert_allclose(time_bins(base,probe,rate),[expect,expect])
