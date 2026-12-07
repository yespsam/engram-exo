"""Offline true/foil matching for auditory cues with a separately scored answer key."""
import argparse
import csv
from dataclasses import dataclass
import io
import itertools
import json
import math
from pathlib import Path
import random
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import loadmat

from engram.cartridge import atomic_write
from tools.affect.dens import file_bytes

PINS = Path(__file__).with_name('cue-pair-sources.json')
SEED = 20261207
SOUNDS = {'standard','oddball','noise'}
SCALP = ('Fp1 AF7 AF3 F1 F3 F5 F7 FT7 FC5 FC3 FC1 C1 C3 C5 T7 TP7 CP5 CP3 CP1 P1 P3 P5 '
         'P7 P9 PO7 PO3 O1 Iz Oz POz Pz CPz Fpz Fp2 AF8 AF4 AFz Fz F2 F4 F6 F8 FT8 FC6 '
         'FC4 FC2 FCz Cz C2 C4 C6 T8 TP8 CP6 CP4 CP2 P2 P4 P6 P8 P10 PO8 PO4 O2').split()


def save(path, obj):
    atomic_write(path, (json.dumps(obj, allow_nan=False, indent=2)+'\n').encode())


@dataclass(frozen=True)
class Epoch:
    sample: int
    sound: str
    no_button: bool
    post: float
    pre: float


def read_epochs(cache, files, fetch):
    def load(name):
        src = files[name]
        return file_bytes(cache/Path(src['path']).name, src, fetch, src['sha256'])

    table = list(csv.DictReader(io.StringIO(load('events.tsv').decode()), delimiter='\t'))
    m = loadmat(io.BytesIO(load('eeg.set')), simplify_cells=True,
                variable_names=['data','chanlocs','srate','event','pnts'])
    rate = int(m['srate'])
    names = [r['labels'] for r in m['chanlocs']]
    if (names[:64]!=SCALP or rate!=256 or m['data'].shape!=(len(names),int(m['pnts']))
            or len(table)!=len(m['event'])):
        raise ValueError('Unexpected clock, reference, event count, or signal layout')
    wave = m['data'][names.index('Pz')].astype(float)-m['data'][:64].mean(axis=0,dtype=float)
    for t, native in zip(table,m['event']):
        sample = int(t['sample'])
        if (sample+1!=native['latency'] or abs(float(t['onset'])*rate-sample)>.51
                or (t['trial_type'],t['value'])!=(native['trial_type'],native['type'])):
            raise ValueError('Native event and TSV disagree')
    buttons = np.array([int(t['sample']) for t in table if t['value']=='response'])
    offsets = [math.ceil(t*rate) for t in (-.7,-.5,-.2,0,.3,.6)]
    trials, previous = [], None
    for row in table:
        value = row['value']
        sound = value.split('_with_')[0]
        if row['trial_type']!='stimulus' or sound not in SOUNDS:
            continue
        eligible = previous=='standard'
        previous = value
        at = int(row['sample'])
        a,b,c,d,e,f = [at+s for s in offsets]
        if not eligible or a<0 or f>len(wave):
            continue
        full = wave[a:f]
        if not np.isfinite(full).all() or np.ptp(full)>150:
            continue
        quiet = sound==value and not np.any(np.abs(buttons-at)<=.6*rate)
        post = float(wave[e:f].mean()-wave[c:d].mean())
        pre = float(wave[b:c].mean()-wave[a:b].mean())
        trials.append(Epoch(at,sound,quiet,post,pre))
    return trials, rate


def foil_pairs(trials, rare, rate, require_quiet=False):
    pool = [t for t in trials if not require_quiet or t.no_button]
    standards = [t for t in pool if t.sound=='standard']
    pairs = []
    for t in pool:
        if t.sound!=rare or not standards:
            continue
        nearest = min(range(len(standards)), key=lambda j: (abs(standards[j].sample-t.sample),standards[j].sample))
        if abs(standards[nearest].sample-t.sample)<=30*rate:
            pairs.append((t,standards.pop(nearest)))
    return pairs


def same_sound_pairs(trials, rate):
    targets = [t for t in trials if t.sound=='oddball']
    pairs = []
    i = 0
    while i+1<len(targets):
        a,b = targets[i:i+2]
        if b.sample-a.sample<=30*rate:
            pairs.append((a,b))
            i += 2
        else:
            i += 1
    return pairs


def make_packet(trials, rate, rng):
    observations, key = [], []

    def append(condition, ordered, which):
        true = ordered[which]
        observations.append(dict(high=true.sound!='standard', post=[t.post for t in ordered],
                                 pre=[t.pre for t in ordered]))
        key.append(dict(condition=condition, candidates=[t.sample for t in ordered], truth=true.sample))

    for condition, rare, quiet in [('target','oddball',False),('no_button','noise',True)]:
        pairs = foil_pairs(trials, rare, rate, quiet)
        want = [i%2 for i in range(len(pairs))]
        rng.shuffle(want)
        for pair, query in zip(pairs,want):
            flip = rng.randrange(2)
            ordered = [pair[flip],pair[1-flip]]
            append(condition, ordered, query^flip)
    for pair in same_sound_pairs(trials,rate):
        flip = rng.randrange(2)
        ordered = [pair[flip],pair[1-flip]]
        append('same_sound',ordered,0)
        append('same_sound',ordered,1)
    order = list(range(len(key)))
    rng.shuffle(order)
    return [observations[i] for i in order], [key[i] for i in order]


def choose(high, pair):
    left, right = pair
    if left==right:
        return None
    return int(right>left) if high else int(right<left)


def blind_score(packet):
    return [[choose(row['high'],row[window]) for window in ('post','pre')] for row in packet]


def reveal(keys, guesses):
    if len(keys)!=len(guesses):
        raise ValueError('Trial count mismatch')
    totals = {}
    for row, picks in zip(keys,guesses):
        correct = row['candidates'].index(row['truth'])
        counts = totals.setdefault(row['condition'],dict(queries=0,post_hits=0.,pre_hits=0.))
        counts['queries'] += 1
        for window, pick in zip(('post','pre'),picks):
            counts[window+'_hits'] += .5 if pick is None else float(pick==correct)
    return totals


def summarize(people, condition):
    scores = [p[condition] for p in people.values() if condition in p
              and p[condition]['queries'] >= (10 if condition=='same_sound' else 5)]
    if not scores:
        return dict(people=0,queries=0,pairs=0,post=None,pre=None,paired_p=None)
    after = np.array([s['post_hits']/s['queries'] for s in scores])
    before = np.array([s['pre_hits']/s['queries'] for s in scores])
    gain = after-before
    n = len(scores)
    queries = sum(s['queries'] for s in scores)
    result = dict(people=n, queries=queries, pairs=queries//2 if condition=='same_sound' else queries,
                  post=float(after.mean()), pre=float(before.mean()), gain=float(gain.mean()))
    if condition!='same_sound':
        exceed = sum(np.sum(gain*signs)>=gain.sum()-1e-12 for signs in itertools.product((-1,1),repeat=n))
        result['paired_p'] = exceed/2**n
    return result


def run(cache, output, audit_dir, fetch=False):
    rng = random.Random(SEED)
    people = {}
    for person, files in sorted(json.loads(PINS.read_text()).items()):
        trials, rate = read_epochs(cache,files,fetch)
        packet, key = make_packet(trials,rate,rng)
        directory = audit_dir/person
        save(directory/'observations.json',packet)
        save(directory/'key.json',key)
        predictions = blind_score(json.loads((directory/'observations.json').read_bytes()))
        save(directory/'predictions.json',predictions)
        people[person] = reveal(json.loads((directory/'key.json').read_bytes()),
                                json.loads((directory/'predictions.json').read_bytes()))
    summary = {c:summarize(people,c) for c in ('target','no_button','same_sound')}
    primary, control = summary['target'], summary['no_button']
    passed = bool(primary['people'] and primary['post']>=.60 and primary['gain']>0 and primary['paired_p']<=.05)
    button_passed = bool(control['people'] and control['post']>.5 and control['gain']>0 and control['paired_p']<=.05)
    save(output,dict(dataset='ds003061',run=2,seed=SEED,primary_passed=passed,
                     no_button_passed=button_passed,summary=summary,people=people))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--fetch',action='store_true')
    parser.add_argument('--audit-dir',type=Path,help='keep anonymous questions, predictions and source keys locally')
    args = parser.parse_args()
    if args.audit_dir:
        run(args.cache,args.output,args.audit_dir,args.fetch)
    else:
        with TemporaryDirectory() as tmp:
            run(args.cache,args.output,Path(tmp),args.fetch)
