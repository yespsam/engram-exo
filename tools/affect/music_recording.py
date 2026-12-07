"""Read the pinned Daly et al. generated-music EDF and its event/label tables."""
import csv
import io
import json
from pathlib import Path

import numpy as np

from .dens import ROOT, file_bytes

RATE = 1000
SENSORS = ('F3', 'F4', 'F7', 'F8', 'C3', 'C4', 'P3', 'P4')
REPORT = ('ft_valance', 'ft_arousal')  # Original file spelling.


class Recording:
    def __init__(self, blob, channels):
        count = int(blob[252:256])
        offset = 256
        fields = []
        for width in (16, 80, 8, 8, 8, 8, 8, 80, 8, 32):
            fields.append([blob[i:i+width].decode('ascii').strip()
                           for i in range(offset, offset+width*count, width)])
            offset += width*count
        self.names = fields[0]
        records = int(blob[236:244])
        if (blob[:8].strip() != b'0' or float(blob[244:252]) != 1 or int(blob[184:192]) != offset
                or set(fields[8]) != {str(RATE)} or len(blob) != offset+records*count*RATE*2):
            raise ValueError('Unexpected EDF layout or sampling clock')
        table = list(csv.DictReader(io.StringIO(channels.decode()), delimiter='\t'))
        if [v['name'].lower() for v in table] != [s.lower() for s in self.names if s != 'Status']:
            raise ValueError('EDF and sidecar disagree on channel order')
        for name in SENSORS:
            index = self.names.index(name)
            if table[index]['type'] != 'EEG' or fields[2][index] != 'uV':
                raise ValueError('Scalp channel identity or unit mismatch')
        self.calibration = {name: [float(fields[j][i]) for j in (3, 4, 5, 6)]
                            for i, name in enumerate(self.names)}
        self.raw = np.frombuffer(blob, dtype='<i2', offset=offset).reshape(records, count, RATE)
        self.samples = records*RATE

    def digital(self, channel):
        return self.raw[:, self.names.index(channel), :].reshape(-1)

    def physical(self, channel):
        low, high, dlow, dhigh = self.calibration[channel]
        if high < low or dlow >= dhigh:
            raise ValueError('Invalid channel calibration')
        return low+(self.digital(channel).astype(float)-dlow)*((high-low)/(dhigh-dlow))


def trial_markers(events, recording):
    table = csv.DictReader(io.StringIO(events.decode()), delimiter='\t')
    marks = np.array([round(float(r['onset'])*RATE) for r in table if r['trial_type']=='768'])
    status = np.rint(recording.physical('Status')).astype(int)
    if len(marks) != 24 or np.any(np.diff(marks[::2]) < 40*RATE):
        raise ValueError('Expected twelve isolated trials')
    gaps = marks[1::2]-marks[::2]
    if np.any((gaps < 1) | (gaps > 100)):
        raise ValueError('Unpaired trial marker')
    starts = []
    for mark in marks:
        near = np.flatnonzero(status[mark-2:mark+3] == 768)
        if len(near) != 1:
            raise ValueError('Cannot uniquely align event with EDF status channel')
        starts.append(int(mark-2+near[0]))
    return starts[::2]


def code_at(signal, start):
    value = float(np.max(signal[start-RATE:start+RATE+1]))*20
    code = round(value)
    if abs(value-code) > .10:
        return None
    return code


def features(values):
    signal = values-np.median(values, axis=1, keepdims=True)
    signal = signal[:, :4]-signal[:, :4].mean(axis=0)
    t = np.arange(len(signal))-(len(signal)-1)/2
    signal -= t[:, None]*(np.sum(t[:, None]*signal, axis=0)/np.sum(t*t))
    span = np.ptp(signal, axis=0)
    if not np.all((span >= .1) & (span <= 250)):
        return np.full(8, np.nan)
    spectrum = abs(np.fft.rfft(signal*np.hanning(len(t))[:, None], axis=0))**2
    freq = np.fft.rfftfreq(len(t), 1/RATE)
    bands = np.array([spectrum[(freq >= a) & (freq < b)].sum(axis=0)
                      for a, b in [(4, 8), (8, 13), (13, 20), (20, 30)]])
    if np.any(bands <= 0):
        return np.full(8, np.nan)
    return np.log(bands[:, ::2]/bands[:, 1::2]).ravel()


def read_runs(cache, fetch):
    sources = json.loads((ROOT/'music-sources.json').read_text())
    for person in range(1, 9):
        for run in range(1, 4):
            prefix = f'sub-{person:02}_task-genMusic{run:02}_'
            blobs = {}
            for s in sources:
                name = Path(s['path']).name
                if name.startswith(prefix):
                    blobs[name[len(prefix):]] = file_bytes(cache/name, s, fetch, s['sha256'])
                    if name.endswith('.edf'):
                        sha = s['sha256']
            recording = Recording(blobs['eeg.edf'], blobs['channels.tsv'])
            starts = trial_markers(blobs['events.tsv'], recording)
            yield person, run, sha, recording, starts
