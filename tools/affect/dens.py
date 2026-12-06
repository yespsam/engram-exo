"""Load DENS film-level self-ratings and sample-accurate EEG windows."""
import csv
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np
from scipy.io import loadmat

from engram.cartridge import atomic_write

ROOT = Path(__file__).parent
SENSORS = ('E9','E22','E33','E45','E58','E70','E83','E96')
RATE = 250


def file_bytes(path, source, fetch, digest, byte_range=None):
    size = source['size'] if byte_range is None else byte_range[1]-byte_range[0]
    if path.is_file():
        data = path.read_bytes()
        if len(data) == size and digest and hashlib.sha256(data).hexdigest() == digest:
            return data
    if not fetch:
        raise ValueError(f'{path.name} missing or changed; use --fetch')
    headers = {'If-Match': '"' + source['etag'] + '"'}
    if byte_range:
        start, end = byte_range
        headers['Range'] = f'bytes={start}-{end-1}'
    req = Request('https://s3.amazonaws.com/openneuro.org/'+source['path'], headers=headers)
    with urlopen(req, timeout=90) as stream:
        if stream.headers.get('ETag', '').strip('"') != source['etag']:
            raise ValueError('Public object revision changed')
        if byte_range and (stream.status != 206 or stream.headers['Content-Range'] !=
                           f"bytes {start}-{end-1}/{source['size']}"):
            raise ValueError('Server returned a different sample range')
        data = stream.read(size+1)
    if len(data) != size or digest and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Source bytes do not match the pinned window')
    atomic_write(path, data)
    return data


def trial_info(person, sources, cache, fetch, *, all_events=False):
    paths = {}
    for key in ('tsv','tsv_beh','set'):
        src = sources[key]
        path = cache/person/Path(src['path']).name
        file_bytes(path, src, fetch, src['sha256'])
        paths[key] = path
    raw = loadmat(paths['set'], simplify_cells=True)
    eeg = raw.get('EEG', raw)
    labels = [c['labels'] for c in eeg['chanlocs']]
    if (eeg['srate'] != RATE or eeg['trials'] != 1 or eeg['nbchan'] != len(labels)
            or len(labels) != 132 or eeg['pnts']*len(labels)*4 != sources['fdt']['size']
            or eeg['data'] != Path(sources['fdt']['path']).name):
        raise ValueError('Header and waveform disagree')
    with paths['tsv'].open() as f:
        events = list(csv.DictReader(f, delimiter='\t'))
    with paths['tsv_beh'].open() as f:
        ratings = list(csv.DictReader(f, delimiter='\t'))
    if len(events) != len(eeg['event']):
        raise ValueError('Event catalog length mismatch')
    for event, native in zip(events, eeg['event']):
        if (event['trial_type'] != native['type'] or
                abs(float(event['onset']) - native['latency']) > .001):
            raise ValueError('Event clock differs from native EEGLAB sample latency')
    onsets = [i for i, e in enumerate(events) if e['trial_type'] == 'stm']
    by_film = {}
    for row in ratings:
        film = Path(row['stimuliName']).stem
        if film in by_film:
            raise ValueError('Repeated film in rating file')
        by_film[film] = row
    trials = []
    for idx, pos in enumerate(onsets):
        event = events[pos]
        film, trial_number = event['label'].rsplit('_', 1)
        if int(trial_number) != idx+1 or eeg['event'][pos]['label'] != event['label']:
            raise ValueError('Unverified trial number or film identity')
        start = int(np.rint(float(event['onset'])))-1  # EEGLAB samples are one-based.
        after = events[pos+1:onsets[idx+1] if idx+1 < len(onsets) else len(events)]
        phase = next((x for x in after if x['trial_type']=='vlnc'), None)
        stop = start + 6*RATE
        timing_ok = (phase is not None and float(phase['onset'])-1 > stop and
                     start >= 4*RATE and stop <= eeg['pnts'] and
                     not any(x['trial_type']=='clic' and float(x['onset'])-1 < stop for x in after))
        rating = by_film.get(film, {})
        y = []
        for key in ('valence', 'arousal'):
            try:
                val = float(rating.get(key, 'nan'))
            except ValueError:
                val = float('nan')
            y.append(val if 1 <= val <= 9 else None)
        eligible = timing_ok and None not in y
        if eligible or all_events:
            trials.append(dict(person=person, index=idx, film=film, start=start, y=y,
                               eligible=eligible))
    return trials, [labels.index(k) for k in SENSORS], len(onsets)


def window(trial, sources, cache, sha, fetch):
    start = trial['start']
    byte_range = ((start-4*RATE)*132*4, (start+6*RATE)*132*4)
    path = cache/trial['person']/f"epoch-{trial['index']:02}.bin"
    return file_bytes(path, sources['fdt'], fetch, sha, byte_range)


def band_features(raw):
    if not np.isfinite(raw).all():
        return None
    signal = raw - np.median(raw, axis=1, keepdims=True)
    signal -= signal.mean(axis=0)
    t = np.arange(len(signal), dtype=float) - (len(signal)-1)/2
    slope = np.sum(t[:, None]*signal, axis=0)/np.sum(t*t)
    signal -= t[:, None]*slope
    span = np.ptp(signal, axis=0)
    keep = (span >= .1) & (span <= 200)
    if np.count_nonzero(keep) < 4:
        return None
    taper = np.hanning(len(signal))[:,None]
    power = abs(np.fft.rfft(signal[:,keep]*taper, axis=0))**2
    frequency = np.fft.rfftfreq(len(signal), 1/RATE)
    bands = np.stack([power[(frequency>=a) & (frequency<b)].sum(axis=0) for a,b in
                      [(4,8),(8,13),(13,20),(20,30)]])
    if np.any(bands.sum(axis=0) <= 0):
        return None
    return np.median(bands/bands.sum(axis=0), axis=1)


def load(cache, fetch=False):
    sources = json.loads((ROOT/'sources.json').read_text())
    hashes = json.loads((ROOT/'segments.json').read_text())
    result, audit, timeline = [], {}, []
    for person, files in sources.items():
        events, channels, count = trial_info(person, files, cache, fetch, all_events=True)
        timeline.extend(events)
        rows = [r for r in events if r['eligible']]
        if set(hashes[person]) != {str(r['index']) for r in rows}:
            raise ValueError('Trial list differs from the pinned sample windows')
        kept = 0
        for trial in rows:
            sha = hashes[person][str(trial['index'])]
            blob = window(trial, files, cache, sha, fetch)
            x = np.frombuffer(blob, dtype='<f4').reshape(2500,132)[:,channels].astype(float)
            before, after = band_features(x[:1000]), band_features(x[1500:])
            if before is None or after is None:
                continue
            result.append(dict(**trial, pre=before, eeg=after, segment_sha256=sha))
            kept += 1
        audit[person] = dict(films=count, timing_and_ratings=len(rows), paired_clean=kept)
    return result, audit, timeline
