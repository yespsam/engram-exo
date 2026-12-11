"""Count observed frames before a shallow return, using already opened fly records."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from tools.fly_crossing_depth import historical_tracks, side
from tools.fly_exploration_step import DEPTH_FILE, DEPTH_PIN, zone
from tools.fly_shallow_location import shallow_returns
from tools.odor_walk_bouts import FPS, segments, verified_json


EVENTS = DEPTH_FILE.parents[1] / 'fly-shallow-location/events.jsonl'
EVENTS_PIN = '5e62a1bd1f9ed5ddde217d49520e23d7c3ebb7f5207955eb69a1a7bb812b31b7'
FOCUS = {'21-A', '24-B', '28-B'}


def histogram(animals):
    counts = Counter(e['returned'] - e['entry'] for animal in animals for e in animal)
    return dict(animals=len(animals), animals_with_returns=sum(bool(a) for a in animals),
                events=sum(counts.values()), frames=dict(sorted(counts.items())))


def describe(source_zip):
    raw = EVENTS.read_bytes()
    if sha256(raw).hexdigest() != EVENTS_PIN:
        raise ValueError('Published event ledger differs')
    groups = defaultdict(list)
    subsets = defaultdict(lambda: defaultdict(list))
    for line in raw.splitlines():
        row = json.loads(line)
        group = f"{row['batch']}_{row['rule']}"
        groups[group].append(row['events'])
        if row['batch'] == 'replication':
            name = f"{row['pair']:02d}-{row['target']}"
            subsets[row['rule']][name if name in FOCUS else 'other_61'].append(row['events'])

    previous = verified_json(DEPTH_FILE, DEPTH_PIN)['groups']['observed']
    expected = {(r['video'], r['arena']): r['returned_shallow'] for r in previous['primary_units']}
    individuals = []
    for identity, distances, old_runs in historical_tracks(source_zip):
        if segments(map(side, distances)) != old_runs:
            raise ValueError(f'Historical frame ledger differs for {identity}')
        # Both a missing sample and a tie interrupt an eligible side visit.
        frames = [zone(d) if d is not None else 0 for d in distances]
        events = shallow_returns(frames)
        if len(events) != expected.pop((identity['video'], identity['arena'])):
            raise ValueError(f'Historical shallow count differs for {identity}')
        groups['historical'].append(events)
        individuals.append(dict(**identity, events=[
            dict(entry=e['entry'], returned=e['returned'], frames=e['returned']-e['entry'],
                 toward='high' if e['peak_zone'] > 0 else 'low') for e in events]))
    if expected:
        raise ValueError('Missing historical individuals')

    return dict(observation_hz=FPS, summaries={k: histogram(v) for k, v in groups.items()},
                replication_subsets={rule: {k: histogram(v) for k, v in members.items()}
                                     for rule, members in subsets.items()},
                historical_individuals=individuals)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_zip', type=Path)
    print(json.dumps(describe(parser.parse_args().source_zip), indent=2))
