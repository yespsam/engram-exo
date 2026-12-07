import unittest

import numpy as np

from tools import pal_confirm as confirm
from tools import pal_report as pal


class ConfirmPALTests(unittest.TestCase):
    def setUp(self):
        self.base = np.array([[[3., 2., 1., 0., -1., -2.]]])
        self.blend = np.array([[[1., 5., 2., 0., -1., -2.]]])
        self.scores = dict(baseline=self.base, blend=self.blend, voice=self.blend)

    def test_switch_needs_voice_agreement_and_sufficient_margin(self):
        self.assertTrue(np.array_equal(confirm.protected(self.scores, 0.), self.blend))
        for voice, threshold in ((self.base, 0.), (self.blend, 2.), (self.blend, None)):
            result = confirm.protected(dict(self.scores, voice=voice), threshold)
            self.assertEqual(result.argmax(), 0)
            np.testing.assert_array_equal(result[..., 1:], self.blend[..., 1:])

    def test_tied_first_reverts_to_baseline_rank(self):
        for method in ("baseline", "blend"):
            scores = {k: v.copy() for k, v in self.scores.items()}
            scores[method][0, 0, :2] = 8
            np.testing.assert_array_equal(confirm.protected(scores, -1.), scores["baseline"])

    def test_exact_count_includes_zero_and_observed_ties(self):
        for diffs in ([], [.2, -.3, 0., .11], [1., -1., 1., -1., 0.]):
            self.assertEqual(confirm.exact(diffs), pal.exact_reference(diffs))

    def test_probe_onset_aliases_have_the_same_timing(self):
        def group(name):
            return list(pal.phase_rows([dict(list="1", trial_type=name, sample="123")]))[0]
        for name in ("TEST_PROBE", "PROBE_START"):
            n, studies, probes, speech = group(name)
            self.assertEqual((n, studies, [r["sample"] for r in probes], speech), (1, [], ["123"], []))

    def test_unity_previous_recording_end_can_follow_the_next_onset(self):
        rows = []
        for j in range(6):
            rows.append(dict(list="1", sample=str(100*j), trial_type="STUDY_PAIR"))
            rows.append(dict(list="1", sample=str(10000+5000*j), trial_type="PROBE_START"))
        for tick, pos in [(15020, 1), (16700, 2), (16800, 2)]:
            rows.append(dict(list="1", trial_type="REC_EVENT", sample=str(tick), probepos=str(pos)))
        voice = confirm.expanded.clocks(rows, 1000.)[3]
        self.assertEqual(voice.tolist(), [-1, 16700, -1, -1, -1, -1])

    def test_list_requires_recorded_windows_for_all_six_candidates(self):
        rows = []
        for n in (1, 2):
            for j in range(6):
                for kind, tick in (("STUDY_PAIR", n*10000+100*j), ("TEST_PROBE", n*10000+5000+500*j)):
                    rows.append(dict(list=str(n), sample=str(tick), trial_type=kind))
        self.assertEqual(confirm.expanded.outside_recording(rows, 1000., 27.6), {2})
        self.assertEqual(confirm.expanded.outside_recording(rows, 1000., 29.), set())
