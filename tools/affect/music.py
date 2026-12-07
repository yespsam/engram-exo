"""Within-clip tracking of reported affect on unseen people and generated music versions."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import zipfile

import numpy as np

from engram.cartridge import atomic_write
from tools.wave_archive import nor_roundtrip, zip_entry
from .music_recording import RATE, REPORT, ROOT, SENSORS, code_at, features, read_runs

BINS = 8
WINDOW = 4*RATE
DIMENSIONS = ('valence', 'arousal')


def archive(traces, metadata, directory):
    raw = np.stack(traces).astype('<i2', copy=False).tobytes()
    metadata['samples_sha256'] = hashlib.sha256(raw).hexdigest()
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        zip_entry(z, 'metadata.json', json.dumps(metadata, sort_keys=True).encode())
        zip_entry(z, 'samples.i16le', raw, zipfile.ZIP_DEFLATED)
    blob = nor_roundtrip(out.getvalue())
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if json.loads(z.read('metadata.json')) != metadata or z.read('samples.i16le') != raw:
            raise ValueError('Report metadata or digitized samples changed after NOR replay')
    if directory:
        atomic_write(directory/(metadata['run']+'.zip'), blob)
    return dict(traces=len(traces), values=len(raw)//2, raw_bytes=len(raw),
                archive_bytes=len(blob), verified=True)


def extract(cache, directory=None, fetch=False):
    catalog = set(json.loads((ROOT/'music-catalog.json').read_text()))
    rows, audit, banks = [], {}, {}
    for person, run, sha, rec, starts in read_runs(cache, fetch):
        key = f'sub-{person:02}_task-genMusic{run:02}'
        stats = Counter()
        audit[key] = stats
        eeg = np.column_stack([rec.physical(ch) for ch in SENSORS])
        y = np.column_stack([rec.physical(ch) for ch in REPORT])
        digital = np.column_stack([rec.digital(ch) for ch in REPORT])
        ghost = rec.physical('ft_ghostvalence')
        ghost_arousal = rec.physical('ft_ghostarousal')
        song, condition = (rec.physical(ch) for ch in ('music', 'trialtype'))
        traces = []
        metadata = dict(schema='daly-report-v1', dataset='ds002725', run=key, source_sha256=sha,
                        sample_rate_hz=RATE, channels=list(REPORT), condition='music and reporting',
                        dimensions=list(DIMENSIONS), layout='trial,time,channel', dtype='<i2',
                        calibration_pmin_pmax_dmin_dmax=[rec.calibration[c] for c in REPORT],
                        length_samples=BINS*WINDOW, trials=[])
        for index, start in enumerate(starts):
            stats['markers'] += 1
            if start < RATE or start+40*RATE > rec.samples:
                stats['outside_recording'] += 1
                continue
            kind, piece = code_at(condition, start), code_at(song, start)
            first = start+2*RATE
            segment = slice(first, first+BINS*WINDOW)
            tracked = np.any(ghost[segment] > .001) or np.any(ghost_arousal[segment] > .001)
            if kind not in (0, 1, 2) or (kind and piece not in catalog) or (kind==0 and (piece!=0 or not tracked)):
                stats['unverified_condition_or_music'] += 1
                continue
            if kind == 2:
                stats['listen_only'] += 1
                continue
            name = 'report' if kind else 'tracking'
            stats[name] += 1
            values = y[segment].reshape(BINS, WINDOW, 2)
            labels = values.mean(axis=1)
            for d, channel in enumerate(REPORT):
                pmin, pmax, dmin, dmax = rec.calibration[channel]
                zero_tolerance = (pmax-pmin)/(dmax-dmin)/2+1e-12
                labels[np.any(abs(values[:, :, d]) <= zero_tolerance, axis=1), d] = np.nan
            if kind:
                trace = digital[segment].copy()
                traces.append(trace)
                metadata['trials'].append(dict(index=index, song=piece, onset_sample=start,
                                               first_sample=first))
                for d, dim in enumerate(DIMENSIONS):
                    stats['sample_changes_'+dim] += int(np.count_nonzero(np.diff(trace[:, d])))
            else:
                labels[:, 0] = (labels[:, 0]-4.5)*20+4.5
            block = eeg[segment].reshape(BINS, WINDOW, len(SENSORS))
            x = np.stack([features(window) for window in block])
            stats[name+'_clean_eeg_windows'] += int(np.isfinite(x).all(1).sum())
            for d, dim in enumerate(DIMENSIONS):
                stats[name+'_missing_'+dim+'_windows'] += int(np.isnan(labels[:, d]).sum())
            rows.append(dict(person=person, run=run, index=index, kind=kind, piece=piece, x=x, y=labels))
        if traces:
            banks[key] = archive(traces, metadata, directory)
    return rows, audit, banks


def fit(rows, target, dim):
    training = [r for r in rows if r['person'] != target and r['kind']==1 and r['piece']%10 in (1, 2)]
    x = np.concatenate([r['x'] for r in training])
    y = np.concatenate([r['y'][:, dim] for r in training])
    time = np.tile(np.arange(BINS), len(training))
    keep = np.isfinite(x).all(axis=1) & np.isfinite(y)
    x, y, time = x[keep], y[keep], time[keep]
    if len(y) <= x.shape[1]:
        raise ValueError('Insufficient independent training data')
    time_mean = np.array([y[time==i].mean() if np.any(time==i) else np.nan for i in range(BINS)])
    center, scale, origin = x.mean(0), x.std(0), y.mean()
    scale[scale < 1e-12] = 1
    z = (x-center)/scale
    gram = np.einsum('ni,nj->ij', z, z)
    rhs = np.einsum('ni,n->i', z, y-origin)
    coef = np.linalg.solve(gram+np.eye(z.shape[1]), rhs)
    def predict(values):
        return origin+np.sum((values-center)/scale*coef, axis=1)
    return predict, time_mean, int(keep.sum())


def correlation(a, b):
    if np.ptp(b) < 1e-10:
        return 0.
    a, b = a-a.mean(), b-b.mean()
    return float(np.sum(a*b)/np.sqrt(np.sum(a*a)*np.sum(b*b)))


def trial_score(y, prediction, time_mean):
    estimates = np.stack([prediction, np.roll(prediction, BINS//2), time_mean])
    keep = np.isfinite(estimates).all(axis=0) & np.isfinite(y)
    if keep.sum() < 4:
        return None, 'too_few_common_windows'
    if np.ptp(y[keep]) < 1e-10:
        return None, 'constant_report'
    return [correlation(y[keep], p[keep]) for p in estimates], 'scored'


def score(rows):
    subjects = {}
    summary = {}
    for dim, title in enumerate(DIMENSIONS):
        for condition, kind in [('report', 1), ('tracking', 0)]:
            key = title+'_'+condition
            people, combined = {}, []
            for person in range(1, 9):
                predict, baseline, n = fit(rows, person, dim)
                values, counts = [], Counter()
                for r in rows:
                    if r['person'] != person or r['kind'] != kind or (kind and r['piece']%10 != 3):
                        continue
                    result, reason = trial_score(r['y'][:, dim], predict(r['x']), baseline)
                    counts[reason] += 1
                    if result is not None:
                        values.append(result)
                means = np.mean(values, axis=0).tolist() if values else None
                if means is not None:
                    combined.append(means)
                people[person] = dict(training_windows=n, counts=counts, means=means)
            subjects[key] = people
            summary[key] = dict(people=len(combined), trials=sum(v['counts']['scored'] for v in people.values()),
                                means=np.mean(combined, axis=0).tolist() if combined else None)
    return subjects, summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--archives', type=Path, help='write the verified per-run ZIP readbacks locally')
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    rows, audit, banks = extract(args.cache, args.archives, args.fetch)
    people, summary = score(rows)
    result = dict(dataset='ds002725', metrics=['aligned_r','shifted_16s_r','training_time_mean_r'],
                  summary=summary, by_person=people, audit=audit, archives=banks)
    atomic_write(args.output, (json.dumps(result, indent=2, allow_nan=False)+'\n').encode())
