"""Fresh fly histories with the locked three-rule comparison and a separate sealed scoring stage."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path

from tools.fly_crossing_depth import side
from tools.fly_exploration_step import own_unit, unpack
from tools.fly_motion_clock import PRIOR, PRIOR_SCORE, RULES, assess_batch, indexed, rule_tracks
from tools.odor_heading import archives
from tools.odor_memory import CUES, Memory
from tools.odor_walk import ARMS, prepare, rows, write_rows
from tools.odor_walk_bouts import PUBLIC, in_windows, verified_json
from tools.wave_archive import read_nor

SEEDS = {'initial': 982451653, 'replication': 961748941}
FILES = ('training', 'archives', 'requests', 'references', 'source', 'blind')
PAIRS = {(pair, target) for pair in range(32) for target in (0, 1)}


def learn(row):
    memory = Memory()
    for port, food in row['events']:
        memory.experience(CUES[int(port != row['train_a_side'])], food)
    return memory


def cold_memory(base, digest):
    if len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('Invalid cold image identifier')
    image = (base/'banks'/digest).read_bytes()
    if sha256(image).hexdigest() != digest:
        raise ValueError('Cold image digest mismatch')
    raw = read_nor(image)
    if set(json.loads(raw)) != {'schema', 'weights'}:
        raise ValueError('Expected a weights-only image')
    return Memory.load(raw)


def observe(base, stage, track_fn=rule_tracks):
    def measure(memory, a_side, seed):
        states, lengths = track_fn(memory, a_side, seed)
        return dict(states=states, path_length=lengths)
    collect_observations(base, stage, measure)


def collect_observations(base, stage, measure):
    records = []
    if stage == 'blind':
        banks = {}
        for r in rows(base/'requests.jsonl'):
            if set(r) != {'token','archive','a_side','seed'} or r['a_side'] not in (-1,1):
                raise ValueError('Unexpected blind input')
            key = r['archive']
            if key not in banks:
                banks[key] = cold_memory(base, key)
            records.append(dict(token=r['token'], **measure(banks[key], r['a_side'], r['seed'])))
    else:
        for r in rows(base/'training.jsonl'):
            records.append(dict(pair=r['pair'], target=r['target'],
                                **measure(learn(r), -r['train_a_side'], r['source_seed'])))
    write_rows(base/(stage+'.jsonl'), records)


def manifest(dest, seeds=SEEDS):
    return dict(master_seeds=seeds, historical_score=PRIOR_SCORE,
                batches={b:{n:sha256((dest/b/(n+'.jsonl')).read_bytes()).hexdigest() for n in FILES}
                         for b in seeds})


def history_seeds(base):
    source = {r['source_seed'] for r in rows(base/'training.jsonl')}
    restart = {r['seed'] for r in rows(base/'requests.jsonl')}
    if len(source) != 32 or len(restart) != 32 or source & restart:
        raise ValueError('Expected 32 distinct source and restart seeds each')
    return source | restart


def audit_fresh(dest):
    old = set.union(*(history_seeds(PUBLIC/b) for b in SEEDS))
    fresh = {b:history_seeds(dest/b) for b in SEEDS}
    if old & (fresh['initial'] | fresh['replication']) or fresh['initial'] & fresh['replication']:
        raise ValueError('Reused walk seed')
    logs = [(root/b/'training.jsonl').read_bytes() for root in (PUBLIC,dest) for b in SEEDS]
    if len(set(logs)) != 4:
        raise ValueError('Reused training log')
    return dict(older_distinct_walk_seeds=len(old), fresh_distinct_walk_seeds={b:len(s) for b,s in fresh.items()},
                overlapping_walk_seeds=0, distinct_training_ledgers=len(set(logs)))


def score_batch(base, historical):
    training = indexed(rows(base/'training.jsonl'))
    sources = indexed(rows(base/'source.jsonl'))
    delivery = indexed(rows(base/'references.jsonl'))
    requests = indexed(rows(base/'requests.jsonl'))
    blind = indexed(rows(base/'blind.jsonl'))
    if training.keys() != PAIRS or sources.keys() != PAIRS:
        raise ValueError('Incomplete training or source roster')
    if len(blind) != 192 or blind.keys() != requests.keys() or blind.keys() != delivery.keys():
        raise ValueError('Incomplete blind roster')
    banks = archives(base)
    empty = Memory().weights
    trained = {key:learn(r).weights for key,r in training.items()}
    own = {k:[] for k in RULES}
    windows = {}
    empty_checked = 0
    pair_noise = {}
    for row in [*sources.values(), *blind.values()]:
        ref = delivery[row['token']] if 'token' in row else row
        pair, target, arm = ref['pair'], ref['target'], ref.get('arm','source')
        trial = (pair,target,arm)
        if trial in windows or (pair,target) not in PAIRS or arm not in ARMS:
            raise ValueError('Invalid or duplicate condition')
        r = training[pair,target]
        if arm != 'source':
            req = requests[ref['token']]
            expected = empty if arm=='empty' else trained[pair,1-target if arm=='swap' else target]
            if banks[req['archive']].weights != expected or req['a_side'] != -r['train_a_side']:
                raise ValueError('Wrong archive or odor geometry')
            if pair_noise.setdefault(pair,req['seed']) != req['seed']:
                raise ValueError('Unpaired restart noise')
        elif r['source_seed'] != training[pair,1-target]['source_seed']:
            raise ValueError('Unpaired source noise')
        states, lengths = row['states'], row['path_length']
        if set(states) != set(RULES) or set(lengths) != set(RULES):
            raise ValueError('Incomplete motion conditions')
        if not all(math.isfinite(x) and x >= 0 for x in lengths.values()):
            raise ValueError('Invalid path length')
        for rule in RULES:
            frames = unpack(states[rule])
            if rule == 'slow_clock':
                windows[trial] = in_windows(list(map(side,frames)))[0]
            if arm=='source' and rule=='baseline' and in_windows(list(map(side,frames)))[0] != r['source']:
                raise ValueError('Source replay differs from original walk')
            if arm == 'own':
                own[rule].append(dict(**own_unit(frames,target),path_length=lengths[rule]))
        if arm == 'empty':
            if states['slow_clock'] != states['noise_only'] or lengths['slow_clock'] != lengths['noise_only']:
                raise ValueError('Zero-drift controls diverged')
            empty_checked += 1
    return assess_batch(own, windows, empty_checked, historical)


def score(dest, sealed, pin):
    expected = verified_json(sealed, pin)
    if manifest(dest) != expected:
        raise ValueError('Fresh trajectory or reference digest mismatch')
    audit = audit_fresh(dest)
    observed = verified_json(PRIOR/'score.json', PRIOR_SCORE)['historical']
    batches = {b:score_batch(dest/b,observed) for b in SEEDS}
    mechanism = all(b['mechanism_passed'] for b in batches.values())
    candidate = all(b['candidate_passed'] for b in batches.values())
    return dict(origin='synthetic', master_seeds=SEEDS, history_audit=audit, historical=observed,
                batches=batches, mechanism_replicated=mechanism, behavior_and_handoff_replicated=candidate,
                fresh_replication_passed=mechanism and candidate)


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
            parser.error('generation requires --batch')
        base = args.directory/args.batch
        if args.stage == 'prepare':
            prepare(base, args.batch, master_seed=SEEDS[args.batch])
        else:
            observe(base, args.stage)
    else:
        if args.stage == 'score' and not (args.receipt and args.receipt_sha256):
            parser.error('scoring requires the sealed receipt and its SHA-256')
        result = manifest(args.directory) if args.stage=='seal' else score(args.directory,args.receipt,args.receipt_sha256)
        print(json.dumps(result, indent=2, allow_nan=False))
