import unittest

try:
    import numpy as np
    from tools.word_location.recording import Recording, match_blocks
except ModuleNotFoundError as exc:
    if exc.name != 'numpy':
        raise
    np = None


@unittest.skipIf(np is None, 'requires research dependencies')
class WordLocationTests(unittest.TestCase):
    def test_unique_behavioral_clock_rejects_ambiguous_sequences(self):
        rts = [617, 813, 1221, 750, 1482, 901, 1770, 445, 903, 1400]
        trials = [dict(block=1, rt=v) for v in rts]
        cues = np.r_[0, np.cumsum(np.array(rts[:-1]) + 3130)]
        pairs = np.column_stack([cues, cues+2300])
        selected, residual = match_blocks(pairs, 1000, trials)
        self.assertEqual(list(selected), list(range(len(rts))))
        np.testing.assert_allclose(residual, 30)
        with self.assertRaisesRegex(ValueError, 'uniquely'):
            match_blocks(pairs, 1000, trials + [dict(block=2, rt=v) for v in rts])

    def test_one_missing_marker_does_not_shift_following_labels(self):
        rng = np.random.default_rng(11)
        rt = rng.integers(250, 2300, 36)
        starts = np.r_[0, np.cumsum(rt[:-1] + 3130)]
        pairs = np.column_stack([starts, starts+2300])
        kept, _ = match_blocks(np.delete(pairs, 17, axis=0), 1000,
                               [dict(block=1, rt=t) for t in rt])
        self.assertEqual(sorted(kept), [i for i in range(len(rt)) if i != 17])
        for i, pair in kept.items():
            np.testing.assert_array_equal(pair, pairs[i])

    def test_only_a_missing_final_outcome_can_be_excluded(self):
        try:
            from tools.word_location.pilot import verified_outcomes
        except ModuleNotFoundError as exc:
            if exc.name not in ('olefile', 'scipy'):
                raise
            self.skipTest('requires word-location research dependencies')
        outcomes = [6, 8, 17]
        truncated = np.array([0, 6, 0, 8, 0])
        self.assertEqual(verified_outcomes(truncated, outcomes, True), 2)
        with self.assertRaises(ValueError):
            verified_outcomes(truncated, outcomes)
        for damaged in ([0, 6, 0, 17, 0], [0, 6, 8, 0, 0]):
            with self.assertRaises(ValueError):
                verified_outcomes(np.array(damaged), outcomes, True)

    def test_signed_native_voltage_through_record_boundary(self):
        rate = 2048
        recording = Recording.__new__(Recording)
        recording.rate = rate
        recording.pairs = [(2*j, 2*j+1) for j in range(5)]
        recording.scale = np.ones(10)
        recording.bias = np.full(10, 2.5)
        ticks = np.arange(4*rate)
        # Negative 24-bit values must sign-extend. A common offset cancels.
        signal = np.full((10, len(ticks)), -400, dtype=np.int32)
        onset = rate-10
        for j in range(5):
            signal[2*j, ticks >= onset] += 5*(j+1)
        signal[0, onset+rate//2] += 200
        rows = signal.reshape(10, 4, rate).transpose(1, 0, 2)
        recording.raw = np.stack([(rows >> bits) & 255 for bits in (0, 8, 16)], axis=-1).astype('u1')
        scalp, eye, good = recording.epoch(onset)
        self.assertFalse(good)
        short_scalp, short_eye, good = recording.epoch(onset, 400)
        self.assertTrue(good)
        np.testing.assert_allclose(short_scalp, np.tile([5,10,15], (75,1)))
        np.testing.assert_allclose(short_eye, np.tile([20,25], 3))
        np.testing.assert_allclose(scalp[:75], short_scalp)
        np.testing.assert_allclose(eye, np.tile([20,25], 11))
