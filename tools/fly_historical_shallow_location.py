"""Recover sampled peak projections for the previously identified Sehdev shallow returns."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from tools.fly_crossing_depth import ledger, observed_distance, side
from tools.fly_exploration_step import zone
from tools.fly_shallow_duration import EVENTS, EVENTS_PIN, FOCUS
from tools.fly_shallow_location import shallow_returns
from tools.odor_walk import STEPS
from tools.odor_walk_bouts import segments, verified_json
from tools.odor_walk_observed import read_recordings


DURATION = EVENTS.parents[1] / 'fly-shallow-duration/duration.json'
DURATION_PIN = '535bd329c8184387e258217cf478a5bbc30035b79edade9d0a1f051a37a352c2'


def positions(events):
    entering = Counter(e['peak_zone'] for e in events)
    leaving = Counter(e['before_entry_zone'] for e in events)
    return dict(events=len(events), toward_high=entering[1], toward_low=entering[-1],
                left_high_deep=leaving[2], left_low_deep=leaving[-2],
                left_midline=leaving[1] + leaving[-1])


def describe(source_zip):
    previous = verified_json(DURATION, DURATION_PIN)['historical_individuals']
    expected = {(r['video'], r['arena']): r['events'] for r in previous}
    starts, recordings, _ = read_recordings(source_zip)
    historical = []
    for track in ledger('observed'):
        video, arena = track['video'], track['arena']
        start = starts[video]
        slots = recordings[video, arena]
        distances = [observed_distance(slots.get(frame)) for frame in range(start, start+STEPS)]
        if segments(map(side, distances)) != track['runs']:
            raise ValueError(f'Historical side sequence differs: {video}, {arena}')
        zones = [zone(d) if d is not None else 0 for d in distances]
        events = shallow_returns(zones)
        bounds = [(e['entry'], e['returned'], 'high' if e['peak_zone'] > 0 else 'low')
                  for e in events]
        if bounds != [(e['entry'], e['returned'], e['toward']) for e in expected.pop((video, arena))]:
            raise ValueError(f'Historical event boundaries or directions differ: {video}, {arena}')
        for event in events:
            first = event['entry'] - 1
            stop = event['returned'] - 1
            peak = max(range(first, stop), key=lambda i: abs(distances[i]))
            historical.append(dict(video=video, arena=arena, test_start_frame=start, **event,
                                   peak_frame=peak+1, signed_peak=distances[peak],
                                   before_entry_projection=distances[first-1]))
    if expected:
        raise ValueError('Incomplete historical roster')

    raw = EVENTS.read_bytes()
    if sha256(raw).hexdigest() != EVENTS_PIN:
        raise ValueError('The sealed simulation event list differs')
    rules = defaultdict(list)
    subsets = defaultdict(lambda: defaultdict(list))
    for line in raw.splitlines():
        row = json.loads(line)
        if row['batch'] == 'replication':
            name = f"{row['pair']:02d}-{row['target']}"
            rules[row['rule']].extend(row['events'])
            subsets[row['rule']][name if name in FOCUS else 'other_61'].extend(row['events'])
    return dict(historical_animals=len(previous), historical=positions(historical),
                replication={k: positions(v) for k, v in rules.items()},
                replication_subsets={k: {n: positions(v) for n, v in group.items()}
                                     for k, group in subsets.items()},
                historical_events=historical)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source_zip', type=Path)
    print(json.dumps(describe(parser.parse_args().source_zip), indent=2, allow_nan=False))
