"""Test spontaneous walking after a learned odor-weight archive crosses a process boundary."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
import random
from statistics import mean, median

from engram.cartridge import atomic_write
from tools.game_save import encode
from tools.odor_memory import CUES, Memory
from tools.wave_archive import program_nor, read_nor

SEEDS = {'initial': 95107, 'replication': 95207}
ARMS = ('source', 'own', 'swap', 'empty')
FILES = ('requests.jsonl', 'behavior.jsonl', 'references.jsonl', 'training.jsonl', 'archives.jsonl')
DT = 1 / 15
WINDOW = 150
STEPS = 6 * WINDOW


def write_rows(path, records):
    atomic_write(path, b''.join(encode(record) + b'\n' for record in records))


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def gaussian_steps(seed):
    rng = random.Random(seed)
    while True:
        yield rng.gauss(0, 1), rng.gauss(0, 1)


def odor_values(memory):
    return [sum(memory.weights[i] for i in cue) / 64 for cue in CUES[:2]]


def walk_positions(memory, a_side, seed, *, steps=None, step_dt=DT, odor_radius=None, dt_at_position=None,
                   step_inertia=False, odor_adaptation=False):
    """Advance one observed frame at a time, projecting each move onto the unit disk."""
    steps = gaussian_steps(seed) if steps is None else iter(steps)
    values = odor_values(memory)
    ports = (0.60 * a_side, -0.60 * a_side)
    exposure = [0., 0.]
    diffusion = math.sqrt(2 * 0.08 * step_dt)
    radius_squared = None if odor_radius is None else odor_radius**2
    x = y = 0.
    last_dx = last_dy = 0.
    for _ in range(STEPS):
        if dt_at_position is not None:
            step_dt = dt_at_position(x, y)
            diffusion = math.sqrt(2 * 0.08 * step_dt)
        gx = gy = 0.
        for index, (port, value) in enumerate(zip(ports, values)):
            dx = port - x
            distance_squared = dx * dx + y * y
            if radius_squared is not None and distance_squared > radius_squared:
                continue
            concentration = math.exp(-2 * distance_squared)
            strength = value * concentration * 4
            if odor_adaptation:
                # Only earlier frames attenuate the current cue. Exposure is local to this walk.
                strength *= 1 - exposure[index] / 4
                exposure[index] += (concentration - exposure[index]) / 15
            gx += strength * dx
            gy -= strength * y
        nx, ny = next(steps)
        dx = 0.55 * step_dt * gx + diffusion * nx
        dy = 0.55 * step_dt * gy + diffusion * ny
        if step_inertia:
            start_x, start_y = x, y
            dx, dy = (dx + last_dx) / 2, (dy + last_dy) / 2
        x += dx
        y += dy
        radius = math.hypot(x, y)
        if radius > 1:
            x, y = x / radius, y / radius
        if step_inertia:
            last_dx, last_dy = x - start_x, y - start_y
        yield x, y


def walk_sides(memory, a_side, seed, *, steps=None):
    """Yield 2 near A, 0 near B and 1 at equal distance, one observation per step."""
    for x, _ in walk_positions(memory, a_side, seed, steps=steps):
        yield 1 if x == 0 else 2 * int(x * a_side > 0)


def walk(memory, a_side, seed):
    """Count twice the frames near A; a tie contributes one half-frame."""
    counts = [0] * 6
    for step, side in enumerate(walk_sides(memory, a_side, seed)):
        counts[step // WINDOW] += side
    return counts


def train_pair(rng, train_a_side):
    """Each physical port presents its odor eight times; paired flies share high/low draws."""
    ports = [-1, 1] * 8
    rng.shuffle(ports)
    visits = [0, 0]
    food = [[int(rng.random() < p) for _ in range(8)] for p in (0.2, 0.8)]
    memories = [Memory(), Memory()]
    histories = [[], []]
    for port in ports:
        odor = int(port != train_a_side)
        for target, memory in enumerate(memories):
            outcome = food[int(odor == target)][visits[odor]]
            memory.experience(CUES[odor], outcome)
            histories[target].append([port, outcome])
        visits[odor] += 1
    return memories, histories


def store(memory, banks, payloads):
    raw = memory.save('weights_only')
    if set(json.loads(raw)) != {'schema', 'weights'}:
        raise ValueError('Unexpected information in archive')
    image = program_nor(raw)
    key = sha256(image).hexdigest()
    if key not in payloads:
        atomic_write(banks / key, image)
        payloads[key] = json.loads(raw)
    return key


def prepare(base, batch, *, master_seed=None):
    base.mkdir(parents=True, exist_ok=False)
    banks = base / 'banks'
    payloads, requests, references, training = {}, [], [], []
    rng = random.Random(SEEDS[batch] if master_seed is None else master_seed)
    empty = store(Memory(), banks, payloads)
    for pair in range(32):
        train_side = 1 if pair % 2 else -1
        memories, events = train_pair(rng, train_side)
        old_seed, new_seed = rng.getrandbits(64), rng.getrandbits(64)
        banks_for_pair = [store(m, banks, payloads) for m in memories]
        for target, memory in enumerate(memories):
            # This reference continues in the old instance without reading any archive.
            source = walk(memory, -train_side, old_seed)
            training.append(dict(pair=pair, target=target, train_a_side=train_side,
                                 events=events[target], source_seed=old_seed, source=source))
            for arm, key in zip(ARMS[1:], (banks_for_pair[target], banks_for_pair[1-target], empty)):
                token = f'{rng.getrandbits(96):024x}'
                requests.append(dict(token=token, archive=key, a_side=-train_side, seed=new_seed))
                references.append(dict(token=token, pair=pair, target=target, arm=arm))
    rng.shuffle(requests)
    write_rows(base/'requests.jsonl', requests)
    write_rows(base/'references.jsonl', references)
    write_rows(base/'training.jsonl', training)
    write_rows(base/'archives.jsonl', [dict(archive=k, state=v) for k,v in sorted(payloads.items())])


def receive(base):
    # Only neutral requests and cold bank files enter this process.
    out = []
    for req in rows(base/'requests.jsonl'):
        if set(req) != {'token','archive','a_side','seed'} or req['a_side'] not in (-1,1):
            raise ValueError('Unexpected blind input')
        image = (base/'banks'/req['archive']).read_bytes()
        if sha256(image).hexdigest() != req['archive']:
            raise ValueError('Cold image digest mismatch')
        raw = read_nor(image)
        if set(json.loads(raw)) != {'schema','weights'}:
            raise ValueError('Reader expected only learned weights')
        out.append(dict(token=req['token'], near_a_twice=walk(Memory.load(raw),req['a_side'],req['seed'])))
    write_rows(base/'behavior.jsonl', out)


def seal(base):
    return {name: sha256((base/name).read_bytes()).hexdigest() for name in FILES}


def preference(counts, target):
    if len(counts) != 6 or any(type(n) is not int or not 0 <= n <= WINDOW * 2 for n in counts):
        raise ValueError('Invalid window occupancy counts')
    sign = 1 if target == 0 else -1
    return [sign * (n / WINDOW - 1) for n in counts]


def score(base, expected):
    if seal(base) != expected:
        raise ValueError('Behavior or references differ from the sealed ledger')
    training = rows(base/'training.jsonl')
    requests = rows(base/'requests.jsonl')
    echoes = rows(base/'behavior.jsonl')
    references = rows(base/'references.jsonl')
    by_id = {r['token']: r['near_a_twice'] for r in echoes}
    tokens = set(by_id)
    if (len(tokens) != len(echoes) or len(tokens) != 192 or len(requests) != len(references) or
            len(requests) != len(tokens) or {r['token'] for r in requests} != tokens or
            {r['token'] for r in references} != tokens):
        raise ValueError('Incomplete or duplicate trial identifiers')
    grouped = {(r['pair'],r['target'],'source'):r['source'] for r in training}
    grouped.update({(r['pair'],r['target'],r['arm']):by_id[r['token']] for r in references})
    if len(training) != 64:
        raise ValueError('Incomplete training roster')
    return evaluate_groups(grouped)


def evaluate_groups(grouped):
    roster = {(pair,target,arm) for pair in range(32) for target in (0,1) for arm in ARMS}
    if set(grouped) != roster:
        raise ValueError('Incomplete condition roster')
    result = {}
    for target in (0,1):
        conditions, scores = {}, {}
        for arm in ARMS:
            windows = [preference(grouped[pair,target,arm], target) for pair in range(32)]
            scores[arm] = [mean(w) for w in windows]
            conditions[arm] = dict(mean=mean(scores[arm]), nonpositive=sum(x<=0 for x in scores[arm]),
                                   windows=[mean(column) for column in zip(*windows)])
        m = {arm: v['mean'] for arm,v in conditions.items()}
        differences = [abs(a-b) for a,b in zip(scores['own'],scores['source'])]
        matches = sum(grouped[pair,target,'swap'] == grouped[pair,1-target,'own'] for pair in range(32))
        gates = dict(learned=m['source'] >= 0.30, retained=m['own'] >= 0.30,
                     close=abs(m['own']-m['source']) <= 0.10, empty=abs(m['empty']) <= 0.15,
                     swapped=m['swap'] <= -0.30, follows_other=matches == 32)
        result['AB'[target]] = dict(conditions=conditions, own_minus_source=m['own']-m['source'],
                                    median_absolute_individual_difference=median(differences),
                                    max_absolute_individual_difference=max(differences),
                                    swap_matches=matches, gates=gates, passed=all(gates.values()))
    return dict(groups=result, passed=all(v['passed'] for v in result.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('prepare','receive','seal','score'))
    parser.add_argument('base', type=Path)
    parser.add_argument('--batch', choices=SEEDS)
    parser.add_argument('--receipt', type=Path)
    args = parser.parse_args()
    if args.stage == 'prepare':
        if not args.batch:
            parser.error('prepare requires --batch')
        prepare(args.base, args.batch)
    elif args.stage == 'receive':
        receive(args.base)
    elif args.stage == 'seal':
        print(json.dumps(seal(args.base), indent=2))
    else:
        if not args.receipt:
            parser.error('score requires --receipt from the sealing commit')
        print(json.dumps(score(args.base, json.loads(args.receipt.read_bytes())), indent=2))
