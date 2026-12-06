import unittest
from copy import deepcopy

from engram.affect import DIMENSIONS, HEADER, image, replay

try:
    import numpy as np
    from tools.affect.study import direction_hits, evaluate, held_out_predictions
except ModuleNotFoundError as exc:
    if exc.name not in ('numpy', 'scipy'):
        raise
    np = None


def sample():
    return dict(dataset='synthetic', person='fixture', rating_source='participant',
                estimate_source='fixture estimator', dimensions=list(DIMENSIONS), scale=[1, 9],
                sample_rate_hz=250, rating_scope='whole-film', estimate_window_seconds=[2, 6],
                individual_uncertainty='uncalibrated', events=[
                    dict(index=0, onset_sample=0, film='A', self_report=[5, None],
                         eeg_estimate=[None, None], window_sha256=None),
                    dict(index=1, onset_sample=900, film='B', self_report=[2, 8],
                         eeg_estimate=[7, 3], window_sha256='0'*64)])


class AffectBankTests(unittest.TestCase):
    def test_roundtrip_preserves_unknown_midpoint_and_disagreement(self):
        data = sample()
        self.assertEqual(replay(image(data)), data)

    def test_corruption_truncation_and_dirty_padding(self):
        original = image(sample())
        for offset in (0, 5, HEADER.size, len(original)-1):
            damaged = bytearray(original)
            damaged[offset] ^= 1
            with self.assertRaises(ValueError):
                replay(damaged)
        with self.assertRaises(ValueError):
            replay(original[:-1])

    def test_invalid_values_order_and_untraceable_estimate(self):
        for field, value in [('index', 0), ('onset_sample', 0), ('self_report', [float('nan'), 7]),
                             ('eeg_estimate', [0, 8]), ('window_sha256', None)]:
            data = sample()
            data['events'][1][field] = value
            with self.assertRaises(ValueError):
                image(data)


@unittest.skipIf(np is None, 'requires research dependencies')
class AffectScoringTests(unittest.TestCase):
    def test_true_ties_excluded_and_prediction_ties_get_half(self):
        count, hits = direction_hits(np.array([0, -1, 1]), np.array([1, 0, -1]))
        np.testing.assert_array_equal(count, [0, 1, 1])
        np.testing.assert_equal(hits, [0, .5, 0])

    def test_withhold_person_and_both_films_do_not_bridge_missing_clip(self):
        rows = [dict(person=p, index=i, film=str(i), eeg=np.array([i+j, i-j]),
                     pre=np.array([i-j, i+j]), y=[float(i+2), float(7-j)], segment_sha256='a'*64)
                for j, p in enumerate('abc') for i in range(5) if (p, i) != ('a', 2)]
        targets = [rows[0], rows[1]]
        noisy = deepcopy(rows)
        for row in noisy:
            if row['person']=='a' or row['film'] in ('0', '1'):
                row['y'] = [1., 9.]
        for k, v in held_out_predictions(rows, targets).items():
            np.testing.assert_array_equal(v, held_out_predictions(noisy, targets)[k])
        scores, _, _ = evaluate(rows, ['a'])
        self.assertEqual(scores['a']['valence']['adjacent_pairs'], 2)
        self.assertEqual(scores['a']['arousal']['unchanged'], 2)
        self.assertIsNone(scores['a']['arousal']['direction']['eeg'])
