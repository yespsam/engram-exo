"""A fixed persistence time for exploration, with unchanged paired odor memories."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import random

from tools.game_save import encode
from tools.odor_memory import CUES, Memory
from tools.odor_walk import DT, STEPS, evaluate_groups, gaussian_steps, rows, seal, walk_sides, write_rows
from tools.odor_walk_bouts import PINS, PUBLIC, in_windows, segments, summarize, verified_json
from tools.wave_archive import program_nor, read_nor

BOUTS = PUBLIC.parent / 'odor-walk-bouts'
BOUT_SCORE = '08866277dde30fb8188c4ab7d83dbd6030ff05076017e52996c9a53fb980815e'
TAU = 0.50
KEEP = math.exp(-DT / TAU)


def persistent_steps(seed):
    choices = random.Random(f'odor-heading-v1/{seed}')
    heading = None
    for x,y in gaussian_steps(seed):
        radius = math.hypot(x,y)
        if not radius:
            yield x,y
        elif heading is None or choices.random() >= KEEP:
            heading = (x/radius, y/radius)
            yield x,y
        else:
            yield radius*heading[0], radius*heading[1]


def paired_runs(memory, side, seed, baseline):
    restored = list(walk_sides(memory, side, seed))
    if in_windows(restored)[0] != baseline:
        raise ValueError('Original six-window counts changed')
    candidate = walk_sides(memory, side, seed, steps=persistent_steps(seed))
    return segments(restored), segments(candidate)


def archives(base):
    result = {}
    for row in rows(base/'archives.jsonl'):
        image = program_nor(encode(row['state']))
        if sha256(image).hexdigest() != row['archive'] or set(row['state']) != {'schema','weights'}:
            raise ValueError('Unrecognized weight archive')
        result[row['archive']] = Memory.load(read_nor(image))
    return result


def receipt(base, batch):
    return dict(batch=batch, old_seal=PINS[batch],
                files={f:sha256((base/f).read_bytes()).hexdigest() for f in ('source.jsonl','blind.jsonl')})


def simulate(stage, batch, out):
    base = PUBLIC / batch
    pins = verified_json(base/'receipt.json', PINS[batch])
    if seal(base) != pins:
        raise ValueError('Original sealed inputs changed')
    banks = archives(base)
    if stage == 'blind':
        baseline = {r['token']:r['near_a_twice'] for r in rows(base/'behavior.jsonl')}
        records = []
        for r in rows(base/'requests.jsonl'):
            old, new = paired_runs(banks[r['archive']],r['a_side'],r['seed'],baseline[r['token']])
            records.append(dict(token=r['token'], baseline=old, candidate=new))
    else:
        own = {(r['pair'],r['target']):r['token'] for r in rows(base/'references.jsonl') if r['arm']=='own'}
        requests = {r['token']:r for r in rows(base/'requests.jsonl')}
        records = []
        for r in rows(base/'training.jsonl'):
            m = Memory()
            for port, food in r['events']:
                m.experience(CUES[int(port != r['train_a_side'])],food)
            req = requests[own[r['pair'],r['target']]]
            if banks[req['archive']].weights != m.weights or req['a_side'] != -r['train_a_side']:
                raise ValueError('Training history or test geometry differs')
            _, new = paired_runs(m,req['a_side'],r['source_seed'],r['source'])
            records.append(dict(pair=r['pair'], target=r['target'], candidate=new))
    write_rows(out/(stage+'.jsonl'), records)


def expand(runs):
    if (any(side not in (0,1,2) or type(n) is not int or n < 1 for side,n in runs)
            or sum(n for _,n in runs) != STEPS):
        raise ValueError('Invalid side ledger')
    return [side for side,n in runs for _ in range(n)]


def orient(runs, target):
    return [[2-s if target else s,n] for s,n in runs]


def score(batch, path, pins, previous):
    if receipt(path,batch) != pins or seal(PUBLIC/batch) != verified_json(PUBLIC/batch/'receipt.json',PINS[batch]):
        raise ValueError('Sealed behavior or reference mismatch')
    controls = {(r['pair'],r['target']):r['runs'] for r in rows(BOUTS/(batch+'-own.jsonl'))}
    by_id = {r['token']:r for r in rows(path/'blind.jsonl')}
    indexed = {}
    tracks = []
    for r in rows(path/'source.jsonl'):
        indexed[r['pair'],r['target'],'source'] = in_windows(expand(r['candidate']))[0]
    refs = rows(PUBLIC/batch/'references.jsonl')
    if len(by_id) != 192 or set(by_id) != {r['token'] for r in refs}:
        raise ValueError('Blind trial set mismatch')
    for r in refs:
        pair, target, arm = r['pair'], r['target'], r['arm']
        trial = by_id[r['token']]
        indexed[pair,target,arm] = in_windows(expand(trial['candidate']))[0]
        if arm == 'own':
            if orient(trial['baseline'],target) != controls[pair,'AB'[target]]:
                raise ValueError('Original frame sequence changed')
            tracks.append(dict(runs=orient(trial['candidate'],target)))
    handoff = evaluate_groups(indexed)
    candidate = summarize(tracks)
    baseline, obs = previous[batch+'-own'], previous['observed']
    closer = {}
    for name, keys in [('crossings',('switches_mean',)),('high_dwell',('high','typical_complete_seconds')),
                       ('low_dwell',('low','typical_complete_seconds'))]:
        b,c,o = baseline,candidate,obs
        for key in keys:
            b,c,o = b[key],c[key],o[key]
        closer[name] = None not in (b,c,o) and abs(c-o) < abs(b-o)
    return dict(baseline=baseline,candidate=candidate,closer=closer,handoff=handoff,
                passed=all(closer.values()) and handoff['passed'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=('source','blind','seal','score'))
    parser.add_argument('base',type=Path)
    parser.add_argument('--batch',choices=PINS)
    parser.add_argument('--receipts',type=Path,help='File containing both independently sealed receipts')
    args = parser.parse_args()
    if args.stage == 'score':
        if not args.receipts:
            parser.error('score requires --receipts')
        pins = json.loads(args.receipts.read_bytes())
        previous = verified_json(BOUTS/'score.json',BOUT_SCORE)
        batches = {b:score(b,args.base/b,pins[b],previous) for b in PINS}
        print(json.dumps(dict(origin='synthetic',tau_seconds=TAU,observed=previous['observed'],
                              batches=batches,adopt=all(v['passed'] for v in batches.values())),
                         indent=2,allow_nan=False))
    elif args.stage == 'seal':
        print(json.dumps({b:receipt(args.base/b,b) for b in PINS},indent=2))
    elif args.batch:
        simulate(args.stage,args.batch,args.base/args.batch)
    else:
        parser.error('choose a batch')
