"""Registered retest of within-person EEG spectral features on anonymized visits."""
import argparse
import configparser
import csv
import io
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from tools.affect.dens import file_bytes

ROOT = Path(__file__).parent
SENSORS = ('F3', 'F4', 'C3', 'C4', 'P3', 'P4', 'O1', 'O2')
BANDS = ((4, 7), (7, 9), (9, 11), (11, 13), (13, 20), (20, 30))
RATE = 500
LENGTH = 4*RATE
TASKS = ('eyesclosed', 'memory')
SEED = 20261207


def layout(header, table, label):
    text = header.decode('utf-8-sig')
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read_string(text[text.index('[Common Infos]'):])
    info = cfg['Common Infos']
    if (info['DataFile'] != label+'_eeg.eeg' or info['DataFormat'] != 'BINARY'
            or info['DataOrientation'] != 'MULTIPLEXED' or info.getfloat('SamplingInterval') != 2000
            or cfg['Binary Infos']['BinaryFormat'] != 'IEEE_FLOAT_32'):
        raise ValueError('Unexpected signal layout or sampling clock')
    count = info.getint('NumberOfChannels')
    entries = [cfg['Channel Infos'][f'Ch{i+1}'].split(',') for i in range(count)]
    metadata = list(csv.DictReader(io.StringIO(table.decode('utf-8-sig')), delimiter='\t'))
    names = [e[0].casefold() for e in entries]
    if len(set(names)) != count or names != [r['name'].casefold() for r in metadata]:
        raise ValueError('Header and sidecar channel names disagree')
    sensors = [names.index(name.casefold()) for name in SENSORS]
    for j in sensors:
        r = metadata[j]
        if r['type'] != 'EEG' or r['units'] not in ('uV','µV') or float(r['sampling_frequency']) != RATE:
            raise ValueError('Unverified sensor unit or sampling frequency')
    gains = np.array([float(entries[j][2]) for j in sensors])
    if not np.isfinite(gains).all() or np.any(gains <= 0):
        raise ValueError('Invalid voltage resolution')
    return count, sensors, gains


def features(blob, count, sensors, gains):
    raw = np.frombuffer(blob, dtype='<f4').reshape(15, LENGTH, count)
    data = raw[:, :, sensors].astype(float)*gains
    good = np.isfinite(data).all(axis=(1,2))
    data = data[good]
    if not len(data):
        return 0, None
    data -= np.median(data, axis=2, keepdims=True)
    t = np.arange(LENGTH, dtype=float)-(LENGTH-1)/2
    data -= data.mean(axis=1, keepdims=True)
    slopes = np.einsum('ntc,t->nc', data, t)/np.sum(t*t)
    data -= t[None,:,None]*slopes[:,None,:]
    span = np.ptp(data, axis=1)
    data = data[np.all((span>=.1) & (span<=200), axis=1)]
    if not len(data):
        return 0, None
    power = abs(np.fft.rfft(data*np.hanning(LENGTH)[None,:,None], axis=1))**2
    freq = np.fft.rfftfreq(LENGTH, 1/RATE)
    bands = np.stack([power[:, (freq>=a)&(freq<b), :].sum(axis=1) for a,b in BANDS], axis=2)
    bands = bands[np.all((bands>0) & np.isfinite(bands), axis=(1,2))]
    n = len(bands)
    if n < 6:
        return n, None
    ratio = bands/bands.sum(axis=2, keepdims=True)
    return n, np.median(np.log(ratio), axis=0).ravel()


def extract(cache, records, label, fetch, copy_control):
    person, visit, _ = label.split('_')
    base = f'ds004148/{person}/{visit}/eeg/{label}_'

    def read(key, suffix, interval=None):
        size, etag, sha = records[label][key]
        source = dict(path=base+suffix, size=size, etag=etag)
        local = label+('_10-70.bin' if interval else '_'+suffix)
        return file_bytes(cache/local, source, fetch, sha, interval)

    params = layout(read('header', 'eeg.vhdr'), read('channels', 'channels.tsv'), label)
    frame = params[0]*4
    size = records[label]['data'][0]
    if size % frame or size < 70*RATE*frame:
        raise ValueError('Invalid waveform size')
    blob = read('data', 'eeg.eeg', (10*RATE*frame, 70*RATE*frame))
    n, feature = features(blob, *params)
    copied = features(memoryview(blob).tobytes(), *params)[1] if copy_control else None
    return n, feature, copied


def similarities(gallery, queries):
    """Accept numeric features only. Columns are anonymized gallery slots."""
    x = np.asarray(gallery, dtype=float)
    y = np.asarray(queries, dtype=float)
    if (x.ndim != 2 or y.ndim != 2 or x.shape[1] != y.shape[1]
            or not np.isfinite(x).all() or not np.isfinite(y).all()):
        raise ValueError('Bad feature matrix')
    scale = x.std(axis=0)
    scale[scale < 1e-8] = 1
    delta = (y[:, None, :]-x[None, :, :])/scale
    dist = np.sqrt(np.sum(delta*delta, axis=2))
    ties = np.abs(dist-dist.min(axis=1, keepdims=True)) <= 1e-12
    return ties/ties.sum(axis=1, keepdims=True)


def grade(weights, key, *, permutations=0):
    n = len(key)
    rows = np.arange(n)
    hits = weights[rows,key].sum()
    result = dict(people=n, correct=float(hits), top1=float(hits/n), chance=1/n)
    if permutations:
        gen = np.random.default_rng(SEED)
        ge = sum(weights[rows,gen.permutation(key)].sum() >= hits-1e-12 for _ in range(permutations))
        result.update(permutations=permutations, greater_or_equal=int(ge),
                      permutation_p=float((ge+1)/(permutations+1)))
    return result


def collect(cache, records, fetch):
    audit, by_person = {}, {}
    sessions = sorted({label.split('_')[1] for label in records})
    for person in sorted({label.split('_')[0] for label in records}):
        visit, counts = {}, {}
        for s in sessions:
            for task in TASKS:
                label = f'{person}_{s}_task-{task}'
                n, value, clone = extract(cache, records, label, fetch, s==sessions[0])
                counts[s+'_'+task] = n
                visit[s,task] = value
                if s == sessions[0]:
                    visit['copy',task] = clone
        audit[person] = counts
        by_person[person] = visit
    return by_person, audit


def evaluate(by_person, session, require):
    first = 'ses-session1'
    vectors = []
    for visit in by_person.values():
        if any(visit[s,t] is None for s in require for t in TASKS):
            continue
        g = [visit[first,t] for t in TASKS]
        q = [visit[session,t] for t in TASKS]
        clone = visit['copy','memory']-visit['copy','eyesclosed']
        vectors.append((g[1]-g[0], q[1]-q[0], g[1], q[1], g[0], q[0], clone))
    n = len(vectors)
    if n < 2:
        raise ValueError('Insufficient common participants')
    # Blind the rows and columns independently, then grade the saved predictions.
    rng = np.random.default_rng(729006)
    enroll, probe = rng.permutation(n), rng.permutation(n)
    z = np.array(vectors)
    weights = {name: similarities(z[enroll, a], z[probe, b])
               for name,a,b in [('contrast',0,1), ('memory',2,3), ('rest',4,5), ('replay',0,6)]}
    key = np.argsort(enroll)[probe]
    scores = {name: grade(matrix, key, permutations=9999 if name=='contrast' else 0)
              for name,matrix in weights.items()}
    return n, scores


def run(cache, output, fetch=False, near=False):
    records = json.loads((ROOT/'continuity-retest-inputs.json').read_text())['records']
    if near:
        records.update(json.loads((ROOT/'continuity-retest-near-inputs.json').read_text())['records'])
    people, audit = collect(cache, records, fetch)
    start = 'ses-session1'
    target = 'ses-session2' if near else 'ses-session3'
    n, scores = evaluate(people, target, (start,target))
    result = dict(dataset='ds004148', sessions=[start,target], selected=len(people), eligible=n,
                  qualified_windows_by_recording=audit, scores=scores)
    if near:
        common = {}
        for s in ('ses-session2','ses-session3'):
            _, common[s] = evaluate(people, s, (start,'ses-session2','ses-session3'))
        result['common_cohort'] = common
    atomic_write(output,(json.dumps(result,indent=2,allow_nan=False)+'\n').encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--near',action='store_true',help='90-minute retest and common-cohort analyses')
    parser.add_argument('--fetch',action='store_true')
    args = parser.parse_args()
    run(args.cache,args.output,args.fetch,args.near)
