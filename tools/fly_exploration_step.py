"""Compare one fixed exploration step with the published fly walk using sealed frame ledgers."""
import argparse
import base64
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
from statistics import mean

from tools.fly_crossing_depth import CLASSES, PRIMARY, counts, excursions, ledger, side
from tools.odor_heading import BOUTS, BOUT_SCORE, archives
from tools.odor_memory import CUES, Memory
from tools.odor_walk import STEPS, evaluate_groups, gaussian_steps, rows, seal, walk_positions, write_rows
from tools.odor_walk_bouts import PINS, PUBLIC, in_windows, segments, verified_json

DEPTH_FILE = PUBLIC.parent / 'fly-crossing-depth/score.json'
DEPTH_PIN = '1bfcc6c71340b5b30963636e4d433fbebac2011b0b44b2151f7493ad5bb1ee4e'
KINDS = ('baseline', 'candidate')


def pack(frames):
    """Five possible states. Each byte encodes a run of one to 51 identical frames."""
    data = bytearray()
    for value, run in groupby(frames):
        length = sum(1 for _ in run)
        while length:
            n = min(51, length)
            data.append(5 * (n - 1) + value + 2)
            length -= n
    return base64.b64encode(data).decode('ascii')


def unpack(text):
    frames = []
    for byte in base64.b64decode(text, validate=True):
        repetitions, value = divmod(byte, 5)
        if byte == 255 or len(frames) + repetitions + 1 > STEPS:
            raise ValueError('Invalid frame run')
        frames.extend([value - 2] * (repetitions + 1))
    if len(frames) != STEPS:
        raise ValueError('Incomplete minute')
    return frames


def zone(distance):
    if distance == 0:
        return 0
    magnitude = 2 if abs(distance) >= PRIMARY else 1
    return magnitude if distance > 0 else -magnitude


def paired_walk(memory, a_side, seed):
    modest = ((x * 0.5, y * 0.5) for x, y in gaussian_steps(seed))
    result = {}
    for name, noise in zip(KINDS, (None, modest)):
        points = walk_positions(memory, a_side, seed, steps=noise)
        result[name] = pack(zone(a_side*x/0.60) for x, _ in points)
    return result


def verify_inputs(batch):
    base = PUBLIC / batch
    if seal(base) != verified_json(base/'receipt.json', PINS[batch]):
        raise ValueError(f'{batch} original input mismatch')
    return base


def simulate(batch, stage, dest):
    base = verify_inputs(batch)
    records = []
    if stage == 'blind':
        banks = archives(base)
        for req in rows(base/'requests.jsonl'):
            walk = paired_walk(banks[req['archive']], req['a_side'], req['seed'])
            records.append(dict(token=req['token'], **walk))
    else:
        for r in rows(base/'training.jsonl'):
            memory = Memory()
            for port, food in r['events']:
                memory.experience(CUES[int(port != r['train_a_side'])], food)
            walk = paired_walk(memory, -r['train_a_side'], r['source_seed'])
            records.append(dict(pair=r['pair'], target=r['target'], **walk))
    write_rows(dest/batch/(stage+'.jsonl'), records)


def receipt(dest):
    return {batch: dict(original_receipt=PINS[batch], files={
        name: sha256((dest/batch/name).read_bytes()).hexdigest()
        for name in ('source.jsonl', 'blind.jsonl')}) for batch in PINS}


def own_unit(frames, target):
    oriented = [-v for v in frames] if target else frames
    entries = list(excursions(oriented))
    classes = counts(entries, 2)
    occupancy = sum(side(v) for v in oriented) / (2*len(frames))
    return dict(crossings=len(entries), occupancy=occupancy, **classes)


def summary(units):
    fields = ('crossings', 'occupancy') + CLASSES
    values = {field: mean(r[field] for r in units) for field in fields}
    return dict(n=len(units), zero_crossings=sum(r['crossings']==0 for r in units), **values)


def score_batch(dest, batch, baseline_units, observed):
    base = verify_inputs(batch)
    refs = {r['token']: r for r in rows(base/'references.jsonl')}
    source_windows = {(r['pair'], r['target']): r['source'] for r in rows(base/'training.jsonl')}
    blind_windows = {r['token']: r['near_a_twice'] for r in rows(base/'behavior.jsonl')}
    old_sides = {(r['pair'], r['target']): r['runs'] for r in ledger(batch)}
    depth_units = {(r['pair'], r['target']): r for r in baseline_units}
    windows = {k: {} for k in KINDS}
    own = {k: [] for k in KINDS}
    for stage in ('source', 'blind'):
        for row in rows(dest/batch/(stage+'.jsonl')):
            if stage == 'source':
                pair, target, arm = row['pair'], row['target'], 'source'
                expected = source_windows[pair, target]
            else:
                ref = refs[row['token']]
                pair, target, arm = ref['pair'], ref['target'], ref['arm']
                expected = blind_windows[row['token']]
            trial = pair, target, arm
            if trial in windows['baseline']:
                raise ValueError('Duplicate trial')
            for kind in KINDS:
                frames = unpack(row[kind])
                sides = list(map(side, frames))
                reading = in_windows(sides)[0]
                windows[kind][trial] = reading
                if kind == 'baseline' and reading != expected:
                    raise ValueError('Control windows changed')
                if arm == 'own':
                    unit = own_unit(frames, target)
                    if kind == 'baseline':
                        key = pair, 'AB'[target]
                        oriented = [2-s for s in sides] if target else sides
                        if (segments(oriented) != old_sides[key] or
                                any(unit[f] != depth_units[key][f] for f in ('crossings',) + CLASSES)):
                            raise ValueError('Original own-archive path changed')
                    own[kind].append(unit)
    handoff = {k: evaluate_groups(windows[k]) for k in KINDS}
    desc = {k: summary(own[k]) for k in KINDS}
    gaps = {k: {f: abs(desc[k][f]-observed[f]) for f in ('returned_shallow', 'reached_depth', 'occupancy')}
            for k in KINDS}
    before, after = gaps['baseline'], gaps['candidate']
    checks = dict(shallow_closer=after['returned_shallow'] < before['returned_shallow'],
                  deep_closer=after['reached_depth'] < before['reached_depth'],
                  occupancy_no_worse=after['occupancy'] <= before['occupancy'],
                  handoff=handoff['candidate']['passed'])
    return dict(means=desc, absolute_gaps=gaps, handoff=handoff, checks=checks, passed=all(checks.values()))


def score(dest, sealed, pin):
    if receipt(dest) != verified_json(sealed, pin):
        raise ValueError('Sealed behavior receipt mismatch')
    depth = verified_json(DEPTH_FILE, DEPTH_PIN)['groups']
    observed = verified_json(BOUTS/'score.json', BOUT_SCORE)['observed']
    hist = depth['observed']
    stats = {k: hist['totals'][str(PRIMARY)][k]/hist['n'] for k in CLASSES}
    stats.update(n=hist['n'], crossings=hist['crossings']/hist['n'], occupancy=observed['occupancy'],
                 zero_crossings=observed['switches_zero'])
    batches = {b: score_batch(dest, b, depth[b]['primary_units'], stats) for b in PINS}
    return dict(origin='synthetic', noise_multiplier=0.5, depth=PRIMARY, historical=stats,
                batches=batches, qualifies_for_fresh_histories=all(v['passed'] for v in batches.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('source', 'blind', 'seal', 'score'))
    parser.add_argument('directory', type=Path)
    parser.add_argument('--batch', choices=PINS)
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--receipt-sha256')
    args = parser.parse_args()
    if args.stage in ('source', 'blind'):
        if not args.batch:
            parser.error('generation needs --batch')
        simulate(args.batch, args.stage, args.directory)
    else:
        if args.stage == 'score' and not (args.receipt and args.receipt_sha256):
            parser.error('score needs the independently sealed --receipt and --receipt-sha256')
        result = (receipt(args.directory) if args.stage == 'seal'
                  else score(args.directory, args.receipt, args.receipt_sha256))
        print(json.dumps(result, indent=2, allow_nan=False))
