"""Compare a slower diffusion clock to noise-only reduction on the same archived fly histories."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean

from tools.fly_crossing_depth import side
from tools.fly_exploration_step import own_unit, pack, receipt, summary, unpack, verify_inputs, zone
from tools.odor_heading import archives
from tools.odor_memory import CUES, Memory
from tools.odor_walk import DT, evaluate_groups, gaussian_steps, rows, walk_positions, write_rows
from tools.odor_walk_bouts import PINS, PUBLIC, in_windows, verified_json

PRIOR = PUBLIC.parent/'fly-exploration-step'
PRIOR_RECEIPT = '4f155df9833cabedc822a212278a046a669ca32c04badec906cfdad65323769c'
PRIOR_SCORE = '42c64ca1c299caefe06437fe085c4cb3b5133b5eaf0dee21d4c8a20e9435c667'
RULES = ('baseline', 'noise_only', 'slow_clock')


def identifier(row):
    return row['token'] if 'token' in row else (row['pair'], row['target'])


def indexed(records):
    index = {identifier(row): row for row in records}
    if len(index) != len(records):
        raise ValueError('Duplicate record')
    return index


def prior_records(batch, stage):
    pins = verified_json(PRIOR/'receipt.json', PRIOR_RECEIPT)
    name = stage+'.jsonl'
    raw = (PRIOR/batch/name).read_bytes()
    if sha256(raw).hexdigest() != pins[batch]['files'][name]:
        raise ValueError('Prior observations changed')
    return indexed([json.loads(line) for line in raw.splitlines()])


def track(points, a_side):
    last = (0.0, 0.0)
    distance = 0.0
    states = []
    for point in points:
        distance += math.dist(last, point)
        states.append(zone(a_side * point[0] / 0.60))
        last = point
    return pack(states), round(distance, 9)


def rule_tracks(memory, a_side, seed):
    half_noise = ((x/2, y/2) for x,y in gaussian_steps(seed))
    paths = (walk_positions(memory, a_side, seed),
             walk_positions(memory, a_side, seed, steps=half_noise),
             walk_positions(memory, a_side, seed, step_dt=DT/4))
    states, lengths = {}, {}
    for name, points in zip(RULES, paths):
        states[name], lengths[name] = track(points, a_side)
    return states, lengths


def walks(memory, a_side, seed, previous):
    states, lengths = rule_tracks(memory, a_side, seed)
    if states['baseline'] != previous['baseline'] or states['noise_only'] != previous['candidate']:
        raise ValueError('Previous frame categories did not replay exactly')
    return dict(slow_clock=states['slow_clock'], path_length=lengths)


def simulate(dest, batch, stage):
    base = verify_inputs(batch)
    previous = prior_records(batch, stage)
    records = []
    if stage == 'blind':
        banks = archives(base)
        for r in rows(base/'requests.jsonl'):
            obs = walks(banks[r['archive']], r['a_side'], r['seed'], previous[r['token']])
            records.append(dict(token=r['token'], **obs))
    else:
        for r in rows(base/'training.jsonl'):
            memory = Memory()
            for port, food in r['events']:
                memory.experience(CUES[int(port != r['train_a_side'])], food)
            obs = walks(memory, -r['train_a_side'], r['source_seed'], previous[identifier(r)])
            records.append(dict(pair=r['pair'], target=r['target'], **obs))
    if indexed(records).keys() != previous.keys():
        raise ValueError('Incomplete generation')
    write_rows(dest/batch/(stage+'.jsonl'), records)


def manifest(dest):
    return dict(prior_behavior=PRIOR_RECEIPT, prior_score=PRIOR_SCORE, batches=receipt(dest))


def score_batch(dest, batch, observed):
    base = verify_inputs(batch)
    delivery = indexed(rows(base/'references.jsonl'))
    own = {rule: [] for rule in RULES}
    windows = {}
    empty_checked = 0
    for stage in ('source', 'blind'):
        previous = prior_records(batch, stage)
        current = indexed(rows(dest/batch/(stage+'.jsonl')))
        if current.keys() != previous.keys():
            raise ValueError('Sealed trial roster differs from original')
        for key,row in current.items():
            ref = row if stage == 'source' else delivery[key]
            pair, target, arm = ref['pair'], ref['target'], ref.get('arm', 'source')
            slow = unpack(row['slow_clock'])
            windows[pair,target,arm] = in_windows(list(map(side, slow)))[0]
            lengths = row['path_length']
            if set(lengths) != set(RULES) or not all(math.isfinite(x) and x >= 0 for x in lengths.values()):
                raise ValueError('Invalid path length')
            if arm == 'empty':
                if (row['slow_clock'] != previous[key]['candidate'] or
                        lengths['slow_clock'] != lengths['noise_only']):
                    raise ValueError('Zero-drift controls diverged')
                empty_checked += 1
            if arm == 'own':
                frames = (unpack(previous[key]['baseline']), unpack(previous[key]['candidate']), slow)
                for rule, walk in zip(RULES, frames):
                    own[rule].append(dict(**own_unit(walk,target), path_length=lengths[rule]))
    return assess_batch(own, windows, empty_checked, observed)


def assess_batch(own, windows, empty_checked, observed):
    """Apply the fixed geometric, occupancy and handoff criteria to either set of histories."""
    handoff = evaluate_groups(windows)
    stats = {rule: dict(**summary(units), path_length=mean(u['path_length'] for u in units))
             for rule,units in own.items()}
    base_stats, noise, slow = (stats[r] for r in RULES)
    ratio = slow['path_length']/noise['path_length']
    paired = [s['occupancy']-n['occupancy'] for s,n in zip(own['slow_clock'],own['noise_only'])]
    mechanism = dict(both_shorter=max(noise['path_length'],slow['path_length']) < base_stats['path_length'],
                     similar_length=0.90 <= ratio <= 1.10, lower_occupancy=mean(paired)<0)
    gaps = {r:{k:abs(stats[r][k]-observed[k]) for k in ('returned_shallow','reached_depth','occupancy')}
            for r in RULES}
    old, new = gaps['baseline'], gaps['slow_clock']
    candidate = dict(shallow_closer=new['returned_shallow'] < old['returned_shallow'],
                     deep_closer=new['reached_depth'] < old['reached_depth'],
                     occupancy_no_worse=new['occupancy'] <= old['occupancy'], handoff=handoff['passed'])
    return dict(means=stats, path_length_ratio=ratio, occupancy_pairs={
        'lower':sum(x<0 for x in paired), 'equal':paired.count(0), 'higher':sum(x>0 for x in paired)},
        mechanism_checks=mechanism, mechanism_passed=all(mechanism.values()), absolute_gaps=gaps,
        candidate_checks=candidate, candidate_passed=all(candidate.values()),
        empty_matches=empty_checked, handoff=handoff)


def score(dest, sealed, pin):
    if manifest(dest) != verified_json(sealed, pin):
        raise ValueError('Sealed motion ledger mismatch')
    observed = verified_json(PRIOR/'score.json', PRIOR_SCORE)['historical']
    batches = {b:score_batch(dest,b,observed) for b in PINS}
    return dict(origin='synthetic', observation_hz=15, clock_fraction=0.25, historical=observed,
                batches=batches, mechanism_supported=all(r['mechanism_passed'] for r in batches.values()),
                qualifies_for_new_histories=all(r['candidate_passed'] for r in batches.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('source','blind','seal','score'))
    parser.add_argument('directory', type=Path)
    parser.add_argument('--batch', choices=PINS)
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--receipt-sha256')
    args = parser.parse_args()
    if args.stage in ('source','blind'):
        if not args.batch:
            parser.error('generation requires --batch')
        simulate(args.directory, args.batch, args.stage)
    else:
        if args.stage == 'score' and not (args.receipt and args.receipt_sha256):
            parser.error('score requires the independently sealed receipt and its SHA-256')
        out = manifest(args.directory) if args.stage=='seal' else score(args.directory,args.receipt,args.receipt_sha256)
        print(json.dumps(out, indent=2, allow_nan=False))
