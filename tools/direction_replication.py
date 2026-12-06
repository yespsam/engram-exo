"""Predict held-out recall directions from separate scalp and ocular recordings in experiment 2."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.held_direction import HEADER, REPETITIONS, write_predictions
from tools.recognition import fit_ridge, ridge_scores
from tools.spatial_iem import direction_channels, fixed_occurrences, total_power
from tools.spatial_recall import side
from tools.spatial_transfer import SOURCE_RESULT, TARGET_LOCK, target_files, target_grid

MODES = ("scalp", "ocular")
FIELDS = HEADER[:4] + [f"{mode}_{i}" for mode in MODES for i in range(8)]
SCALP = set("Fp1 Fz F3 F7 CP5 FC5 FC1 C3 PO3 PO7 CP1 Pz P3 P7 O1 Oz O2 P4 P8 PO8 CP2 Cz C4 PO4 CP6 FC6 FC2 F4 F8 Fp2".split())


def inputs(cache, fetch):
    source = json.loads(SOURCE_RESULT.read_text())
    specs = json.loads(TARGET_LOCK.read_text())
    cache.mkdir(parents=True, exist_ok=True)
    return [(p, cache, specs[str(p)], fetch, source) for p in sorted(map(int, specs))]


def occurrences(names, condition, source):
    recall = np.flatnonzero(condition == 2)
    if not np.isin(condition, [1, 2]).all():
        raise ValueError("Invalid recall condition")
    catalog = set(names[recall])
    train = sorted(catalog.intersection(source["train_items"]))
    test = sorted(catalog.intersection(source["test_items"]))
    if (len(train), len(test), len(catalog)) != (39, 41, 80):
        raise ValueError("Unexpected object partition")
    early, groups = fixed_occurrences(names[recall], train, test, REPETITIONS)
    return recall[early], recall[groups], test


def pre_response_input(data, rows, channels, times):
    ends = np.arange(-796, 1249, 4)
    idx = np.searchsorted(times, ends)
    if not np.array_equal(times[idx], ends) or not np.array_equal(times[idx - 1], ends - 2):
        raise ValueError("Expected a complete pre-response grid at 500 Hz")
    wave = data[np.ix_(rows, channels, idx)].astype(float)
    wave += data[np.ix_(rows, channels, idx - 1)]
    return dict(times=ends, data=wave * .5)


def ocular_directions(features, ntrain, bins):
    return np.column_stack([ridge_scores(fit_ridge(features[:ntrain], (bins == k).astype(int)), features[ntrain:])
                            for k in range(8)])


def predict_person(args):
    person, cache, spec, fetch, source = args
    beh, eeg = target_files(cache, person, spec, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    labels, times = target_grid(eeg, len(names), person)
    nscalp = int(eeg["nScalpChans"])
    scalp = labels[:nscalp]
    dropped = set(np.atleast_1d(eeg["droppedElectrodes"]).tolist())
    if set(scalp) != SCALP - dropped or not dropped <= SCALP or set(scalp) & dropped:
        raise ValueError("Unexpected active scalp montage")
    eyes = [labels.index(k) for k in ("HEOG", "VEOG")]
    early, groups, _ = occurrences(names, beh["cond"], source)
    angles = np.asarray(beh["presented"][early], dtype=float)
    keep = (eeg["artifactIndCleaned"][early] == 0) & (side(angles) >= 0)
    bins = np.floor(angles[keep] % 360 / 45).astype(int)
    if len(np.unique(bins)) != 8:
        return []
    rows = np.r_[early[keep], groups.ravel()]
    r = pre_response_input(eeg["data"], rows, [*range(nscalp), *eyes], times)
    power = total_power(r, np.arange(len(rows)), list(range(nscalp + 2)), pre_response=True)
    n = len(bins)
    head = direction_channels(power[:n, :nscalp], bins, power[n:, :nscalp])
    eog = r["data"][:, nscalp:]
    baseline = (r["times"] >= -200) & (r["times"] < 0)
    volts = eog[:, :, r["times"] >= 588].mean(axis=-1) - eog[:, :, baseline].mean(axis=-1)
    if not (power[:, nscalp:] > 0).all():
        raise ValueError("Invalid EOG power")
    eye = ocular_directions(np.column_stack([np.log(power[:, nscalp:]), volts]), n, bins)
    vectors = np.column_stack([head, eye])
    if not np.isfinite(vectors).all():
        raise ValueError("Non-finite direction scores")
    return [(person, names[idx], rep, idx, *v) for idx, rep, v in
            zip(groups.ravel(), np.tile(REPETITIONS, len(groups)), vectors)]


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
