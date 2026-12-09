"""Read fixed ridge margins and change only the first/last decision thresholds."""
import numpy as np

from source_memory.paired_send import LEADS
from tools.active_send import CHANNELS, TRAIN, windows
from tools.active_send_agreement import BOUNDS, split_flashes
from tools.budget_stress import signal, wave_hash
from tools.offset_rules import ZERO, half_bits
from tools.recognition import fit_ridge, ridge_scores
from tools.retry_simulation import LABEL, decode

PAIRS = [(LEADS.index(a), LEADS.index(b)) for a, b in CHANNELS]


def half_features(wave):
    scalp, stim = wave
    times, signs, groups = split_flashes(stim, stim.shape[1])
    differences = np.stack([scalp[a] - scalp[b] for a, b in PAIRS])
    return [windows(differences, times[ix], signs[ix], BOUNDS, (-25, 0)) for ix in groups[1:]]


class FixedReceiver:
    def __init__(self, calibration):
        self.calibration = calibration
        features = np.array([half_features(wave) for wave in calibration])
        self.models = [fit_ridge(features[:, half, :], TRAIN) for half in (0, 1)]

    def measure(self, waves):
        # The established receiver independently supplies the ten-flash label and validates the zero arm.
        legacy = decode(self.calibration, waves)
        valid = [i for i, (scalp, _) in enumerate(waves) if np.isfinite(scalp).all()]
        scores = [None] * len(waves)
        if valid:
            features = np.array([half_features(waves[i]) for i in valid])
            margins = [ridge_scores(model, features[:, j, :]) for j, model in enumerate(self.models)]
            quantized = np.floor(10000 * np.column_stack(margins)).astype(int).tolist()
            for i, pair in zip(valid, quantized):
                scores[i] = pair
        if rows_at(scores, ZERO, legacy) != legacy:
            raise ValueError("zero thresholds disagree with the frozen receiver")
        return scores, legacy


def rows_at(scores, thresholds, legacy):
    if len(scores) != len(legacy):
        raise ValueError("wave and score rosters differ")
    rows = []
    for pair, previous in zip(scores, legacy):
        a, b = half_bits(pair, thresholds)
        rows.append(dict(decoded=previous["decoded"],
                         readings=dict(first=None if a is None else LABEL[a], last=None if b is None else LABEL[b])))
    return rows


def known_block(seed, receiver):
    bits = np.random.default_rng([seed, 21]).permutation([0, 1]*256).tolist()
    scores, chunks = [], []
    # Chunking bounds memory and leaves a separate raw signal digest for each consecutive 64 trials.
    for start in range(0, len(bits), 64):
        ids = range(start, start+64)
        waves = [signal(bits, seed, i, 4, "baseline", 0) for i in ids]
        measured, _ = receiver.measure(waves)
        scores.extend(measured)
        chunks.append(wave_hash(ids, waves))
    return dict(seed=seed, scores=scores, wave_sha256=chunks), "".join("LR"[b] for b in bits)
