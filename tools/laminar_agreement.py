"""External replay on the public Reichert et al. laminar-light attention task."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from engram.cartridge import atomic_write
from tools.active_send import CHANNELS, features, stats, value, windows
from tools.active_send_agreement import BOUNDS, split_flashes
from tools.recognition import predict
from tools.repfr_word_audit import require
from tools.research_lock import file_digest

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'docs/laminar-agreement'
SOURCES = DOC / 'sources.json'
METHOD = DOC / 'method-lock.json'
CODE = ['tools/laminar_agreement.py', 'docs/LAMINAR_AGREEMENT_PROTOCOL.md',
        'docs/laminar-agreement/sources.json', 'tools/active_send.py',
        'tools/active_send_agreement.py', 'tools/recognition.py', 'tools/research_lock.py',
        'source_memory/paired_format.py', 'tools/research-requirements.txt',
        'tools/repfr_word_audit.py', 'engram/cartridge.py']
TRAIN = np.repeat([1, 0], 12)
BLIND = ('srate', 'label', 'data', 'heog', 'veog', 'stim', 'feedbacksamp')
STREAMS = ('eeg', 'eye', 'pre', 'first', 'last')
TEN = STREAMS[:3]


def store(path, data):
    atomic_write(path, (json.dumps(data, indent=2, allow_nan=False) + '\n').encode())


def store_rows(path, rows):
    atomic_write(path, ''.join(json.dumps(r, separators=(',', ':')) + '\n' for r in rows).encode())


def method_hashes():
    return {name: file_digest(ROOT / name) for name in CODE}


def sources(raw):
    for filename, pin in json.loads(SOURCES.read_bytes()).items():
        data = (raw / filename).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        require(digest == pin['sha256'] and len(data) == pin['bytes']
                and hashlib.md5(data).hexdigest() == pin['md5'],
                f'Published input mismatch: {filename}')
        b = loadmat(io.BytesIO(data), variable_names=['bciexp'], simplify_cells=True)['bciexp']
        yield Path(filename).stem, b, digest


def project(raw, out):
    out.mkdir(parents=True, exist_ok=True)
    index = {}
    for person, b, digest in sources(raw):
        arrays = {k: b[k] for k in BLIND}
        arrays['label'] = np.asarray(arrays['label'], dtype=str)
        path = out / (person + '.npz')
        np.savez(path, **arrays)
        index[person] = dict(mat_sha256=digest, blind_sha256=file_digest(path))
    store(out / 'index.json', index)


def blank(trial, reason):
    return dict(trial=trial, **dict.fromkeys(STREAMS), status='unknown', reason=reason)


def timing_error(stim, stop):
    if not np.isin(stim, [0, 1]).all():
        return 'nonbinary_stimulus'
    try:
        split_flashes(stim, stop)
    except ValueError as exc:
        return str(exc)
    return None


def decode(b):
    require(set(b) == set(BLIND), 'Unexpected blind fields')
    data, stim = b['data'], b['stim']
    labels = list(b['label'])
    n = data.shape[2]
    stop = b['feedbacksamp']
    require(b['srate'] == 250 and n > 0 and data.shape == (len(labels), 4000, n)
            and len(set(labels)) == len(labels) and stim.shape == (2, 4000, n)
            and b['heog'].shape == b['veog'].shape == (4000, n)
            and stop.shape == (n,), 'Unexpected channel, time or trial dimensions')
    leads = [(labels.index(a), labels.index(c)) for a, c in CHANNELS]
    vectors = {name: [] for name in STREAMS}
    test_ids = []
    rows = {t: blank(t, 'invalid_calibration') for t in range(len(TRAIN)+1, n+1)}
    if n < len(TRAIN) or np.any(stop[:len(TRAIN)] != 0):
        return n, 'missing_no_feedback_calibration', list(rows.values())
    for i in range(n):
        training = i < len(TRAIN)
        boundary = 4000 if training else int(stop[i]) - 1
        flashes = stim[:, :, i]
        reason = 'missing_feedback_time' if not training and not 0 < boundary < 4000 else None
        reason = reason or timing_error(flashes, boundary)
        if not reason:
            scalp = np.stack([data[a, :, i] - data[c, :, i] for a, c in leads])
            eye = np.stack([b['heog'][:, i], b['veog'][:, i]])
            times, signs, (_, first, last) = split_flashes(flashes, boundary)
            f = features(scalp, eye, flashes, boundary)
            for name, ix in [('first', first), ('last', last)]:
                f[name] = windows(scalp, times[ix], signs[ix], BOUNDS, (-25, 0))
            if not all(np.isfinite(v).all() for v in f.values()):
                reason = 'nonfinite_features'
        if reason:
            if training:
                return n, f'calibration_trial_{i+1}: {reason}', list(rows.values())
            rows[i+1] = blank(i+1, reason)
            continue
        for name in STREAMS:
            vectors[name].append(f[name])
        if not training:
            test_ids.append(i+1)
    if test_ids:
        for name, vals in vectors.items():
            x = np.asarray(vals)
            bits = predict(x[:len(TRAIN)], TRAIN, x[len(TRAIN):])
            for trial, bit in zip(test_ids, bits):
                rows[trial][name] = int(bit)
        for trial in test_ids:
            row = rows[trial]
            row.update(status='delivered' if row['first'] == row['last'] else 'retry', reason=None)
    return n, None, list(rows.values())


def receive(blind_dir, out):
    index = json.loads((blind_dir / 'index.json').read_bytes())
    people = [Path(name).stem for name in json.loads(SOURCES.read_bytes())]
    require(set(index) == set(people), 'Blind source roster differs')
    inventory, rows = {}, []
    for person in people:
        path = blind_dir / (person + '.npz')
        require(file_digest(path) == index[person]['blind_sha256'], f'Blind input changed: {person}')
        with np.load(path, allow_pickle=False) as archive:
            n, reason, trials = decode({k: archive[k] for k in archive.files})
        inventory[person] = dict(trials_in_file=n, calibration_issue=reason, **index[person])
        rows.extend(dict(person=person, **r) for r in trials)
    store(out / 'inventory.json', inventory)
    store_rows(out / 'predictions.jsonl', rows)


def reference(raw, out):
    rows = []
    for person, b, _ in sources(raw):
        expected, intention = b['expected'], b['intention']
        require(len(expected) == len(intention) == b['data'].shape[2], 'Incomplete reference vectors')
        for i in range(len(TRAIN), len(expected)):
            rows.append(dict(person=person, trial=i+1,
                             expected=value(expected[i]), intention=value(intention[i])))
    store_rows(out, rows)


def valid_bit(bit):
    return type(bit) is int and bit in (0, 1)


def align(inventory, rows, answers):
    ids = [(p, t) for p, meta in inventory.items()
           for t in range(len(TRAIN)+1, meta['trials_in_file']+1)]
    for ledger in (rows, answers):
        require([(r['person'], r['trial']) for r in ledger] == ids, 'Trial roster mismatch')
    for row, key in zip(rows, answers):
        require(all(key[k] is None or valid_bit(key[k]) for k in ('expected', 'intention')),
                'Invalid reference value')
        if row['status'] == 'unknown':
            require(all(row[k] is None for k in STREAMS) and row['reason'], 'Invalid unknown')
        else:
            require(all(valid_bit(row[k]) for k in STREAMS) and row['reason'] is None,
                    'Incomplete readings')
            status = 'delivered' if row['first'] == row['last'] else 'retry'
            require(row['status'] == status, 'Status differs from sealed readings')


def compare(records, ref):
    counts = Counter(dict.fromkeys(('correct', 'wrong', 'retry', 'unknown',
                                    'missing_reference', 'delivered_missing_reference'), 0))
    controls = {group: dict(scored=0, **dict.fromkeys(TEN, 0)) for group in ('all_readable', 'delivered')}
    for row, key in records:
        y, status = key[ref], row['status']
        counts['missing_reference'] += y is None
        if status in ('unknown', 'retry'):
            counts[status] += 1
        elif y is None:
            counts['delivered_missing_reference'] += 1
        else:
            counts['correct' if y == row['first'] else 'wrong'] += 1
        if y is None or status == 'unknown':
            continue
        for group in (('all_readable', 'delivered') if status == 'delivered' else ('all_readable',)):
            controls[group]['scored'] += 1
            for k in TEN:
                controls[group][k] += row[k] == y
    scored = counts['correct'] + counts['wrong']
    return dict(attempts=len(records), **counts, wrong_fraction=counts['wrong']/scored if scored else None,
                ten_flash_hits=controls)


def score(out, keypath, receipt):
    def read_rows(path):
        return [json.loads(line) for line in path.read_bytes().splitlines()]

    require(receipt == seal(out, keypath), 'Sealed input SHA-256 mismatch')
    inventory = json.loads((out / 'inventory.json').read_bytes())
    rows, keys = read_rows(out / 'predictions.jsonl'), read_rows(keypath)
    align(inventory, rows, keys)
    records = list(zip(rows, keys))
    result = {}
    for ref in ('expected', 'intention'):
        people = {p: compare([item for item in records if item[0]['person'] == p], ref)
                  for p in inventory}
        rates = [p['wrong_fraction'] for p in people.values() if p['wrong_fraction'] is not None]
        result[ref] = dict(total=compare(records, ref), by_person=people, person_mean_wrong=stats(rates))
    paired = [(key['expected'], key['intention']) for key in keys
              if key['expected'] is not None and key['intention'] is not None]
    return dict(people=len(inventory), attempts=len(rows), references_paired=len(paired),
                references_disagree=sum(a != b for a, b in paired), **result)


def seal(out, keypath):
    return dict(method_sha256=file_digest(METHOD), inventory_sha256=file_digest(out / 'inventory.json'),
                predictions_sha256=file_digest(out / 'predictions.jsonl'), references_sha256=file_digest(keypath))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    stages = cli.add_subparsers(dest='stage', required=True)
    for stage, names in [('project', ('raw', 'blind_dir')), ('receive', ('blind_dir', 'out')),
                         ('reference', ('raw', 'keypath')), ('seal', ('out', 'keypath', 'receipt')),
                         ('score', ('out', 'keypath', 'receipt', 'result'))]:
        sub = stages.add_parser(stage)
        for name in names:
            sub.add_argument(name, type=Path)
    a = cli.parse_args()
    require(json.loads(METHOD.read_bytes()) == method_hashes(), 'Method lock mismatch')
    if a.stage == 'project':
        project(a.raw, a.blind_dir)
    elif a.stage == 'receive':
        receive(a.blind_dir, a.out)
    elif a.stage == 'reference':
        reference(a.raw, a.keypath)
    elif a.stage == 'seal':
        store(a.receipt, seal(a.out, a.keypath))
    else:
        store(a.result, score(a.out, a.keypath, json.loads(a.receipt.read_bytes())))


if __name__ == '__main__':
    main()
