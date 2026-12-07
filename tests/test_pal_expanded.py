import unittest

import numpy as np

from tools.pal_expanded import clocks, fit, predictions


class ExpandedPALTests(unittest.TestCase):
    def test_first_vocal_event_cannot_be_replaced_with_a_later_word(self):
        rows = []
        for j in range(6):
            for kind, tick in (("STUDY_PAIR", 1000*j), ("TEST_PROBE", 10000+5000*j)):
                rows.append(dict(list="1", trial_type=kind, sample=str(tick)))
        for tick in (10200, 11500, 16000, 26900):
            rows.append(dict(list="1", trial_type="REC_EVENT", sample=str(tick)))
        numbers, _, _, voice = clocks(rows, 1000.)
        self.assertEqual(numbers, [1])
        self.assertEqual(voice.tolist(), [-1, 16000, -1, 26900, -1, -1])

    def test_fit_uses_only_training_people_and_produces_convex_weights(self):
        rng = np.random.default_rng(7)
        archives = {"train": dict(evidence=rng.normal(size=(1,6,6,10)), index={1:0},
                                  valid=np.ones((1,6),bool), scores={})}
        truth = {"train": [(1,0,1,0),(1,1,1,1),(1,2,2,4)], "held": [(999,0,0,0)]}
        weights = fit(archives, truth, ["train"])
        self.assertAlmostEqual(weights.sum(), 1.)
        self.assertTrue((weights >= 0).all())
        self.assertEqual(predictions(archives["train"],weights)["blend"].shape, (1,6,6))
