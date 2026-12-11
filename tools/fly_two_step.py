"""Preregistered two-step exploration, with separate preparation, cold reads, sealing and scoring."""
import argparse
import json
from pathlib import Path
import random

from tools.fly_crossing_depth import side
from tools.fly_exploration_step import own_unit, summary, unpack
from tools.fly_fresh_clock import PAIRS, history_seeds, learn, manifest, observe
from tools.fly_motion_clock import PRIOR, PRIOR_SCORE, indexed, track
from tools.fly_shallow_location import shallow_returns
from tools.odor_heading import archives
from tools.odor_memory import Memory
from tools.odor_walk import ARMS, evaluate_groups, gaussian_steps, prepare, rows, train_pair, walk_positions
from tools.odor_walk_bouts import PUBLIC, in_windows, verified_json


SEEDS = {'initial': 1739265411, 'replication': 1987403629}
RULES = ('baseline', 'two_step')


def seed_plan():
    """Follow the frozen prepare() RNG order, without producing a walk."""
    occupied = {95107, 95207, 982451653, 961748941}
    for root in (PUBLIC, PUBLIC.parent/'fly-fresh-clock'):
        for batch in SEEDS:
            occupied.update(history_seeds(root/batch))
    if len(set(SEEDS.values())) != len(SEEDS) or occupied.intersection(SEEDS.values()):
        raise ValueError('Master seed collision')
    occupied.update(SEEDS.values())
    plan = {}
    for batch, master in SEEDS.items():
        rng = random.Random(master)
        pairs = []
        for pair in range(32):
            train_pair(rng, 1 if pair % 2 else -1)
            source, restart = rng.getrandbits(64), rng.getrandbits(64)
            if source == restart or source in occupied or restart in occupied:
                raise ValueError('Walk seed collision')
            occupied.update((source, restart))
            pairs.append((source, restart))
            for _ in range(6):
                rng.getrandbits(96)
        plan[batch] = pairs
    return plan


def two_step(innovations):
    previous_x = previous_y = 0.
    for x, y in innovations:
        yield (previous_x+x)/2, (previous_y+y)/2
        previous_x, previous_y = x, y


def trajectories(memory, a_side, seed):
    states, lengths = {}, {}
    for rule, steps in zip(RULES, (None, two_step(gaussian_steps(seed)))):
        states[rule], lengths[rule] = track(walk_positions(memory, a_side, seed, steps=steps), a_side)
    return states, lengths


def check_inputs(base, pairs):
    training = indexed(rows(base/'training.jsonl'))
    requests = indexed(rows(base/'requests.jsonl'))
    refs = indexed(rows(base/'references.jsonl'))
    if training.keys() != PAIRS or requests.keys() != refs.keys() or len(refs) != 192:
        raise ValueError('Incomplete roster')
    if {(r['pair'],r['target'],r['arm']) for r in refs.values()} != {
            (p,t,a) for p,t in PAIRS for a in ARMS[1:]}:
        raise ValueError('Missing archive condition')
    weights = {k:learn(r).weights for k,r in training.items()}
    banks, empty = archives(base), Memory().weights
    for token, r in refs.items():
        p,t,arm = r['pair'],r['target'],r['arm']
        req, tr = requests[token], training[p,t]
        expected = empty if arm=='empty' else weights[p,1-t if arm=='swap' else t]
        if ((tr['source_seed'],req['seed']) != pairs[p] or req['a_side'] != -tr['train_a_side']
                or banks[req['archive']].weights != expected):
            raise ValueError('Walk seeds, geometry or archive mismatch')
    return training, refs


def ranked(individuals, sign):
    selected = sorted((r for r in individuals if sign*r['delta'] > 0),
                      key=lambda r: (-sign*r['delta'],r['id']))[:3]
    return dict(ids=[r['id'] for r in selected], subtotal=sum(r['delta'] for r in selected),
                remainder=sum(r['delta'] for r in individuals)-sum(r['delta'] for r in selected))


def batch_score(base, pairs, historical):
    training, refs = check_inputs(base, pairs)
    source, blind = (indexed(rows(base/(k+'.jsonl'))) for k in ('source','blind'))
    if source.keys() != training.keys() or blind.keys() != refs.keys():
        raise ValueError('Incomplete trajectories')
    units = {r:{} for r in RULES}
    windows = {r:{} for r in RULES}
    empty_paths = {}
    for row in [*source.values(), *blind.values()]:
        ref = refs[row['token']] if 'token' in row else row
        p,t,arm = ref['pair'],ref['target'],ref.get('arm','source')
        for rule in RULES:
            packed = row['states'][rule]
            frames = unpack(packed)
            counts = in_windows(list(map(side, frames)))[0]
            windows[rule][p,t,arm] = counts
            if arm=='source' and rule=='baseline' and counts != training[p,t]['source']:
                raise ValueError('Original source windows differ')
            if arm=='empty' and empty_paths.setdefault((p,rule),packed) != packed:
                raise ValueError('Paired empty paths differ')
            if arm=='own':
                unit = own_unit(frames,t)
                events = shallow_returns(frames)  # duration is invariant to target orientation
                if len(events) != unit['returned_shallow']:
                    raise ValueError('Duration count mismatch')
                short = sum(e['returned']-e['entry'] <= 2 for e in events)
                units[rule][p,t] = dict(**unit, short=short, longer=len(events)-short)
    means = {r:summary(list(u.values())) for r,u in units.items()}
    gaps = {r:{k:abs(means[r][k]-historical[k]) for k in ('returned_shallow','reached_depth','occupancy')}
            for r in RULES}
    handoff = {r:evaluate_groups(w) for r,w in windows.items()}
    old, new = (gaps[r] for r in RULES)
    checks = dict(shallow_closer=new['returned_shallow'] < old['returned_shallow'],
                  deep_closer=new['reached_depth'] < old['reached_depth'],
                  occupancy_no_worse=new['occupancy'] <= old['occupancy'], handoff=handoff['two_step']['passed'])
    individuals = []
    for p,t in sorted(PAIRS):
        before, after = (units[r][p,t] for r in RULES)
        individuals.append(dict(id=f"{p:02d}-{'AB'[t]}", baseline=before, two_step=after,
                                delta=after['returned_shallow']-before['returned_shallow']))
    durations = {r:{k:sum(u[k] for u in us.values()) for k in ('short','longer','returned_shallow')}
                 for r,us in units.items()}
    return dict(means=means, absolute_gaps=gaps, handoff=handoff, checks=checks,
                passed=all(checks.values()), durations=durations, individuals=individuals,
                increases=ranked(individuals,1), decreases=ranked(individuals,-1))


def score(dest, receipt, pin):
    if verified_json(receipt,pin) != manifest(dest,SEEDS):
        raise ValueError('Sealed observation or reference digest mismatch')
    plan = seed_plan()
    hist = verified_json(PRIOR/'score.json',PRIOR_SCORE)['historical']
    batches = {b:batch_score(dest/b,plan[b],hist) for b in SEEDS}
    return dict(origin='synthetic', master_seeds=SEEDS, historical=hist,
                batches=batches, passed=all(b['passed'] for b in batches.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('prepare','source','blind','seal','score'))
    parser.add_argument('directory', type=Path)
    parser.add_argument('--batch', choices=SEEDS)
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--receipt-sha256')
    args = parser.parse_args()
    if args.stage in ('prepare','source','blind'):
        if not args.batch:
            parser.error('this stage requires --batch')
        base = args.directory/args.batch
        if args.stage=='prepare':
            plan = seed_plan()
            prepare(base,args.batch,master_seed=SEEDS[args.batch])
            check_inputs(base,plan[args.batch])
        else:
            observe(base,args.stage,trajectories)
    elif args.stage=='seal':
        print(json.dumps(manifest(args.directory,SEEDS),indent=2))
    else:
        if not args.receipt or not args.receipt_sha256:
            parser.error('scoring requires an independently pinned receipt')
        print(json.dumps(score(args.directory,args.receipt,args.receipt_sha256),indent=2,allow_nan=False))
