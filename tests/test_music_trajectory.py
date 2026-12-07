import unittest

try:
    import numpy as np
    from tools.affect.music import fit, trial_score
    from tools.affect.music_recording import code_at, features
except ModuleNotFoundError as exc:
    if exc.name not in ('numpy', 'scipy'):
        raise
    np = None


@unittest.skipIf(np is None, 'requires research dependencies')
class MusicTrajectoryTests(unittest.TestCase):
    def test_control_uses_common_windows_and_preserves_unknowns(self):
        y = np.arange(8, dtype=float)
        pred = y.copy()
        pred[[2, 3]] = np.nan
        r, reason = trial_score(y, pred, np.ones(8))
        valid = [0, 1, 4, 5]
        self.assertEqual(reason, 'scored')
        self.assertAlmostEqual(r[0], 1.)
        self.assertAlmostEqual(r[1], np.corrcoef(y[valid], np.roll(pred, 4)[valid])[0, 1])
        self.assertEqual(r[2], 0.)
        pred[4] = np.nan
        self.assertEqual(trial_score(y, pred, y)[1], 'too_few_common_windows')
        self.assertEqual(trial_score(np.ones(8), y, y)[1], 'constant_report')

    def test_training_does_not_include_target_person_version_three_or_tracking(self):
        rng = np.random.default_rng(300)
        rows = [dict(person=p, kind=k, piece=s, x=rng.normal(size=(8, 8)), y=rng.normal(size=(8, 2)))
                for p in (1, 2, 3) for k in (0, 1) for s in (281, 282, 283)]
        first, baseline, n = fit(rows, 1, 0)
        for row in rows:
            if row['person']==1 or row['piece']==283 or not row['kind']:
                row['y'][:] = 1e6
        other, time, count = fit(rows, 1, 0)
        self.assertEqual(n, 32)
        self.assertEqual(count, n)
        np.testing.assert_array_equal(baseline, time)
        np.testing.assert_array_equal(first(rows[0]['x']), other(rows[0]['x']))

    def test_codes_and_flat_scalp(self):
        channel = np.zeros(3000)
        channel[1500] = 14.15
        self.assertEqual(code_at(channel, 1500), 283)
        channel[1500] = 14.167
        self.assertIsNone(code_at(channel, 1500))
        self.assertTrue(np.isnan(features(np.zeros((4000, 8)))).all())
