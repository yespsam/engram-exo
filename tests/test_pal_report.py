import unittest

import numpy as np

from tools.pal_report import assess, exact_reference, first_credit, power_change, timing_model


class PairedReportTests(unittest.TestCase):
    def test_first_vocalization_and_real_report_over_prefilled_answers(self):
        words = [f"W{i}" for i in range(12)]
        rows = []
        for i in range(6):
            rows.append(dict(list="1", trial_type="STUDY_PAIR", sample=str(1000*i),
                             study_1=words[2*i], study_2=words[2*i+1], serialpos=str(i+1)))
        for j, i in enumerate([2, 0, 1, 3, 5, 4]):
            start = 20000 + 10000*j
            rows.append(dict(list="1", trial_type="TEST_PROBE", sample=str(start), serialpos=str(i+1),
                             probepos=str(j+1), probe_word=words[2*i], resp_word="IGNORED"))
            for k, word in enumerate([["W3"], ["<>", "W1"], ["W2"], ["W7"], ["W8"], ["W9"]][j]):
                delay = 400 if j == 5 else 1200 + 500*k
                rows.append(dict(list="1", trial_type="REC_EVENT", sample=str(start + delay),
                                 probepos=str(j+1), resp_word=word, response_time=str(delay/1000)))
        got, lists, _ = assess(rows, 1000)
        self.assertEqual(lists["shuffled"], 1)
        self.assertEqual(got, [(1, 0, 2, 1), (1, 3, 3, 3), (1, 4, 5, 4)])

    def test_power_ratio_and_equal_score_credit(self):
        signal = np.random.default_rng(4).normal(size=(5, 250))
        np.testing.assert_allclose(power_change(signal, 2*signal, 500), np.log(4))
        self.assertEqual(first_credit(np.array([2, 2, 0]), 1), .5)
        self.assertEqual(exact_reference([0., .5])["at_least"], 2)

    def test_progress_model_keeps_held_out_person_and_non_errors_out(self):
        other = [(1, 0, 0, 0), (1, 0, 0, 4)]
        model = timing_model({"a": [(1, 0, 3, 5)], "b": other}, "a", True)
        self.assertEqual(np.argmax(model[0]), 4)
        self.assertEqual(model[0, 0], model[0, 5])
