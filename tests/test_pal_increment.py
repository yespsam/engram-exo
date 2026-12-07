import unittest

import numpy as np

from tools import pal_increment as study


class IncrementTests(unittest.TestCase):
    def test_prompt_cannot_influence_standardization_or_selected_target(self):
        clock = np.arange(1,7,dtype=float)
        signal = np.array([1., 2., 7., 4., 5., 6.])
        prior, normalized, target = study.candidates(clock, signal, 2, 5)
        signal[2] = -5000.
        p2, n2, t2 = study.candidates(clock, signal, 2, 5)
        np.testing.assert_array_equal(prior, p2)
        np.testing.assert_array_equal(normalized, n2)
        self.assertEqual((target,t2), (4,4))
        with self.assertRaises(ValueError):
            study.candidates(clock, signal, 2, 2)

    def test_calibration_preserves_clock_when_neural_evidence_is_uninformative(self):
        case = (np.zeros(5),np.zeros(5),2)
        self.assertEqual(study.fit_weight([[case]]), 0.)

    def test_duplicating_one_persons_trials_preserves_their_weight(self):
        signal = np.array([-1., 0., 0., 0., 1.])
        prior = np.zeros(5)
        good, uninformative = (prior,signal,4),(prior,signal,1)
        before = study.fit_weight([[good],[uninformative]])
        self.assertGreater(before,0.)
        self.assertAlmostEqual(before,study.fit_weight([[good]*7,[uninformative]]))
