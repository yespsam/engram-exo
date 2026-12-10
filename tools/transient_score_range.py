"""Describe continuous agreement scores in the opened transient-bias session."""
import argparse
from collections import Counter
import json
from pathlib import Path

import numpy as np

from source_memory.paired_format import LEADS, capture_blocks
from source_memory.paired_send import CAL, manifest_rows
from tools.active_send import TRAIN, save, windows
from tools.active_send_agreement import BOUNDS, split_flashes
from tools.paired_packet_demo import digest
from tools.paired_recall_inputs import capture_digests, load
from tools.recognition import fit_ridge, ridge_scores
from tools.simulated_nor_bench import require


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / 'docs/paired-transient-bias'
ARMS = ('normal', 'early_left', 'early_right')
HALVES = ('first', 'last')
PINS = {'original': '809075873f8d6dd41d156cb1cd2a46551a216ca5a581ae14f9df9415bc3fed91',
        'paired': '817a307124e233aff6f9dfe867a38998ce6ea0ed798f55e362dd49f047afe8b3'}


def verify_inputs(base):
    for stage, expected in PINS.items():
        seal = Path(stage) / 'seal.json'
        require(digest(base/seal) == digest(PUBLIC/seal) == expected, f'{stage} receipt mismatch')
    original = load(PUBLIC/'original/seal.json')
    require(load(PUBLIC/'paired/seal.json')['files']['original/seal.json'] == PINS['original'],
            'unlinked receipts')
    files = ['original/manifest.json', 'private/key.json']
    for arm in ARMS:
        path = f'{arm}/original'
        require(capture_digests(base/path/'capture.npz') == original['arrays'][path],
                f'{arm} capture mismatch')
        files.extend(f'{path}/{name}' for name in ('predictions.json', 'packets.asend.jsonl'))
    for name in files:
        require(digest(PUBLIC/name) == original['files'][name], f'{name} differs from original seal')


def agreement_features(manifest, path):
    rows = manifest_rows(manifest)
    with np.load(path, allow_pickle=False) as capture:
        values, labels, _, _, batches = capture_blocks(manifest, capture, rows)
    channels = [labels.index(k) for k in LEADS]
    vectors = {name: [] for name in HALVES}
    ids = []
    previous_end = -1
    for i, (row, (events, end)) in enumerate(zip(rows, batches)):
        start = events[0][0] - 50
        require(start > previous_end and [side for _, side in events] == row['green_left'],
                'invalid optical alignment')
        previous_end = end
        samples = values[start:end, channels].T.astype(float)
        if not np.isfinite(samples).all():
            require(i >= CAL, 'missing calibration signal')
            continue
        stim = np.zeros((2, end-start), dtype=np.int8)
        for at, side in events:
            stim[1-side, at-start] = 1
        scalp = samples[:8:2] - samples[1:8:2]
        times, signs, (_, first, last) = split_flashes(stim, end-start)
        for half, indices in zip(HALVES, (first, last)):
            vectors[half].append(windows(scalp, times[indices], signs[indices], BOUNDS, (-25, 0)))
        if i >= CAL:
            ids.append(row['trial'])
    return ids, {half: np.asarray(x) for half, x in vectors.items()}


def reference(x):
    scores = []
    for i in range(CAL):
        keep = np.arange(CAL) != i
        model = fit_ridge(x[keep], TRAIN[keep])
        scores.append(ridge_scores(model, x[i:i+1])[0])
    by_side = {}
    for code, side in enumerate(('left', 'right')):
        aligned = np.asarray(scores)[TRAIN == code] * (2*code - 1)
        by_side[side] = {'low': float(aligned.min()), 'high': float(aligned.max()),
                         'held_out': aligned.tolist()}
    return by_side


def evaluate_reading(score, limits):
    side = 'right' if score >= 0 else 'left'
    low, high = limits[side]['low'], limits[side]['high']
    aligned = abs(float(score))
    distance = aligned - float(np.clip(aligned, low, high))
    return dict(score=float(score), side=side, aligned=aligned, distance=distance)


def band(readings):
    distances = [v['distance'] for v in readings.values()]
    low, high = min(distances) < 0, max(distances) > 0
    if low and high:
        return 'mixed'
    if low:
        return 'below'
    return 'above' if high else 'inside'


def analyse(base):
    verify_inputs(base)
    manifest = load(PUBLIC/'original/manifest.json')
    roster = [r['trial'] for r in manifest_rows(manifest)[CAL:]]
    calibration, models, limits = {}, {}, {}
    trials = {}
    for arm in ARMS:
        ids, vectors = agreement_features(manifest, base/arm/'original/capture.npz')
        scored = {tid: {} for tid in ids}
        for half, matrix in vectors.items():
            training = matrix[:CAL]
            if arm == 'normal':
                calibration[half] = training
                models[half] = fit_ridge(training, TRAIN)
                limits[half] = reference(training)
            require(np.array_equal(training, calibration[half]), 'calibration features differ')
            for tid, value in zip(ids, ridge_scores(models[half], matrix[CAL:])):
                scored[tid][half] = evaluate_reading(value, limits[half])
        records = []
        predictions = load(PUBLIC/arm/'original/predictions.json')['trials']
        require([p['trial'] for p in predictions] == roster, 'prediction roster differs')
        for i, p in enumerate(predictions, 1):
            tid = p['trial']
            readings = scored.get(tid)
            signs = {h: readings[h]['side'] if readings else None for h in HALVES}
            require(signs == p['readings'], 'score signs disagree with sealed predictions')
            records.append(dict(number=i, trial=tid, readings=readings,
                                band=band(readings) if readings else 'missing'))
        trials[arm] = records

    key = load(PUBLIC/'private/key.json')
    require([r['trial'] for r in key['trials']] == roster and key['session'] == manifest['session'],
            'confirmation roster differs')
    counts = {}
    for arm, records in trials.items():
        ledger = PUBLIC/arm/'original/packets.asend.jsonl'
        packets = [json.loads(line) for line in ledger.read_bytes().splitlines()]
        require([p['trial_id'] for p in packets] == roster, 'packet roster differs')
        by_outcome = {outcome: Counter() for outcome in ('correct', 'opposite', 'unassessable')}
        for row, packet, report in zip(records, packets, key['trials']):
            side = packet['intent_label']
            status = packet['delivery_status']
            if status == 'delivered':
                require(row['readings'] and all(v['side'] == side for v in row['readings'].values()),
                        'sealed delivery disagrees with readings')
            outcome = 'unassessable'
            if status == 'delivered' and report['report'] is not None:
                outcome = 'correct' if side == report['report'] else 'opposite'
            row.update(report=report['report'], original_status=status, original_label=side, outcome=outcome)
            by_outcome[outcome][row['band']] += 1
        counts[arm] = by_outcome
    return dict(origin='synthetic', study_id=key['study_id'], session=key['session'],
                receipts=PINS, calibration=limits, counts=counts, trials=trials)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture_dir', type=Path, nargs='?', default=ROOT/'build/paired-transient-bias')
    args = parser.parse_args()
    save(ROOT/'build/transient-score-range.json', analyse(args.capture_dir))
