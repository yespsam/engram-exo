"""Compare eight-direction scalp and ocular scores in paired study and retrieval trials."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.direction_replication import calibration, inputs, model_vectors, montage, occurrences, original_vectors
from tools.held_direction import HEADER, REPETITIONS, write_predictions
from tools.spatial_transfer import paired_window, target_files

CONDITIONS = {"study": 1, "recall": 2}
WINDOWS = ("early", "late", "original")
MODES = ("scalp", "ocular")
FIELDS = HEADER[:4] + [f"{w}_{m}_{k}" for w in WINDOWS for m in MODES for k in range(8)]


def isolated_features(data, rows, channels, times, start, baseline):
    wave = paired_window(data, rows, channels, times, start, start + 500)
    volts = wave[:, -2:].mean(axis=-1) - baseline
    centered = wave - wave.mean(axis=-1, keepdims=True)
    hann = np.hanning(126)[:-1]
    spectrum = np.fft.rfft(centered * hann, axis=-1)
    # A 500 ms segment has a 2 Hz Fourier spacing.
    power = (np.abs(spectrum[:, :, 4:7]) ** 2).sum(axis=-1)
    return power, volts


def candidate_splits(names, condition, source):
    splits = {key: occurrences(names, condition, source, code) for key, code in CONDITIONS.items()}
    if max(v[0].max() for v in splits.values()) >= min(v[1].min() for v in splits.values()):
        raise ValueError("Cross-condition overlap between calibration and testing")
    if splits["study"][2] != splits["recall"][2]:
        raise ValueError("Study and retrieval use different held-out objects")
    return splits


def predict_person(args):
    person, cache, specs, fetch, source = args
    beh, eeg = target_files(cache, person, specs, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    times, channels, nscalp = montage(eeg, names, person)
    splits = candidate_splits(names, beh["cond"], source)
    output = []
    for early, groups, _ in splits.values():
        train, bins = calibration(early, beh["presented"], eeg["artifactIndCleaned"])
        if len(set(bins)) != 8:
            return []
        rows = np.r_[train, groups.ravel()]
        data = eeg["data"]
        baseline = paired_window(data, rows, channels[-2:], times, -200, 0).mean(axis=-1)
        vectors = []
        for start in (0, 750):
            power, volts = isolated_features(data, rows, channels, times, start, baseline)
            vectors.append(model_vectors(power, volts, nscalp, bins))
        vectors.append(original_vectors(data, rows, channels, times, nscalp, bins))
        for idx, rep, vec in zip(groups.ravel(), np.tile(REPETITIONS, len(groups)), np.column_stack(vectors)):
            output.append((person, names[idx], rep, idx, *vec))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    predict = commands.add_parser("predict")
    predict.add_argument("cache", type=Path)
    predict.add_argument("ledger", type=Path)
    predict.add_argument("--fetch", action="store_true")
    predict.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    print(write_predictions(inputs(args.cache, args.fetch), predict_person, FIELDS, args.ledger, args.jobs))
