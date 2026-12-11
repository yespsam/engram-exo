"""Describe excursions on previously opened fly tracks after verifying their frame ledgers."""
import argparse
from hashlib import sha256
from itertools import groupby
import json
import math
from pathlib import Path

from tools.odor_heading import BOUTS, archives
from tools.odor_walk import STEPS, rows, seal, walk_positions
from tools.odor_walk_bouts import HIGH, LOW, PINS, PUBLIC, TIE, measure, segments, verified_json
from tools.odor_walk_observed import read_recordings

SIDE_PINS = {
    'initial': 'fcf88bf11d1f8d5fe03848df0eaebb84010597956def8a285c5ddd10b4db12c1',
    'replication': '24ccb7ebf202f702b5c229d369269e01857f25399cdb902acd7aeb38dc6db44b',
    'observed': '9fe853730133bc541bad439ff00da0cc49b54f3ff155d2e05e06220a6654d8ee',
}
DEPTHS = (0.125, 0.25, 0.5)
PRIMARY = 0.25
CLASSES = ('returned_shallow', 'reached_depth', 'censored')


def side(distance):
    if distance is None:
        return None
    if distance == 0:
        return TIE
    return HIGH if distance > 0 else LOW


def observed_distance(point):
    if point is None or 'NA' in point:
        return None
    x, y, hx, hy, lx, ly = map(float, point)
    if not all(map(math.isfinite, (x, y, hx, hy, lx, ly))) or (hx, hy) == (lx, ly):
        return None
    to_low = (x - lx)**2 + (y - ly)**2
    to_high = (x - hx)**2 + (y - hy)**2
    # Signed projection onto the port axis in units of half the port separation.
    return (to_low - to_high) / ((hx - lx)**2 + (hy - ly)**2)


def excursions(distances):
    """For each observed entry, return maximum depth and whether a direct return was seen."""
    runs = []
    for zone, group in groupby(distances, key=side):
        peak = max(abs(v) for v in group) if zone in (HIGH, LOW) else None
        runs.append(peak)
    for i in range(1, len(runs)):
        if runs[i-1] is not None and runs[i] is not None:
            yield runs[i], i+1 < len(runs) and runs[i+1] is not None


def counts(entries, threshold):
    deep = sum(peak >= threshold for peak, _ in entries)
    shallow = sum(peak < threshold and returned for peak, returned in entries)
    return dict(returned_shallow=shallow, reached_depth=deep, censored=len(entries)-deep-shallow)


def ledger(group):
    name = 'observed' if group == 'observed' else f'{group}-own'
    raw = (BOUTS / f'{name}.jsonl').read_bytes()
    if sha256(raw).hexdigest() != SIDE_PINS[group]:
        raise ValueError(f'{name} published side ledger changed')
    return [json.loads(line) for line in raw.splitlines()]


def simulated_tracks(batch):
    base = PUBLIC / batch
    if seal(base) != verified_json(base/'receipt.json', PINS[batch]):
        raise ValueError(f'{batch} archive receipt mismatch')
    banks = archives(base)
    requests = {r['token']: r for r in rows(base/'requests.jsonl')}
    own = {(r['pair'], 'AB'[r['target']]): requests[r['token']]
           for r in rows(base/'references.jsonl') if r['arm'] == 'own'}
    for record in ledger(batch):
        pair, target = record['pair'], record['target']
        req = own[pair, target]
        high_side = req['a_side'] if target == 'A' else -req['a_side']
        walk = walk_positions(banks[req['archive']], req['a_side'], req['seed'])
        yield dict(pair=pair, target=target), [high_side*x/0.60 for x, _ in walk], record['runs']


def historical_tracks(path):
    starts, recordings, _ = read_recordings(path)
    for record in ledger('observed'):
        video, arena = record['video'], record['arena']
        slots = recordings[video, arena]
        distances = [observed_distance(slots.get(frame))
                     for frame in range(starts[video], starts[video]+STEPS)]
        yield dict(video=video, arena=arena), distances, record['runs']


def summarize(tracks):
    totals = {depth: dict.fromkeys(CLASSES, 0) for depth in DEPTHS}
    units = []
    for identity, distances, old_runs in tracks:
        if len(distances) != STEPS or segments(map(side, distances)) != old_runs:
            raise ValueError(f'Frame ledger differs for {identity}')
        entries = list(excursions(distances))
        if len(entries) != measure(old_runs)['switches']:
            raise ValueError(f'Crossing count differs for {identity}')
        for depth in DEPTHS:
            by_class = counts(entries, depth)
            for label in CLASSES:
                totals[depth][label] += by_class[label]
            if depth == PRIMARY:
                units.append(dict(**identity, crossings=len(entries), **by_class))
    return dict(n=len(units), crossings=sum(u['crossings'] for u in units),
                totals=totals, primary_units=units)


def analyze(source_zip):
    groups = {batch: summarize(simulated_tracks(batch)) for batch in PINS}
    groups['observed'] = summarize(historical_tracks(source_zip))
    observed = groups['observed']
    fractions = {}
    for batch in PINS:
        sim = groups[batch]
        gap = sim['crossings']/sim['n'] - observed['crossings']/observed['n']
        fractions[batch] = {}
        for depth in DEPTHS:
            sim_shallow = sim['totals'][depth]['returned_shallow']/sim['n']
            real_shallow = observed['totals'][depth]['returned_shallow']/observed['n']
            fractions[batch][depth] = (sim_shallow - real_shallow)/gap if gap else None
    return dict(primary_depth=PRIMARY, groups=groups, shallow_fraction_of_mean_gap=fractions)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_zip', type=Path, help='unchanged Sehdev Data_S1.zip')
    print(json.dumps(analyze(parser.parse_args().source_zip), indent=2, allow_nan=False))
