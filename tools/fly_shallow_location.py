"""Locate observed shallow returns in the sealed, quantized own-archive records."""
from itertools import groupby
import json

from tools.fly_crossing_depth import PRIMARY, side
from tools.fly_exploration_step import own_unit, unpack
from tools.fly_fresh_clock import manifest
from tools.fly_fresh_clock_breakdown import RECEIPT, ROOT, SCORE
from tools.odor_walk import rows
from tools.odor_walk_bouts import verified_json


def shallow_returns(frames):
    """Frames are oriented to the high-reward odor. Output frame numbers start at 1."""
    events = []
    start = 0
    for _, values in groupby(frames, key=side):
        visit = list(values)
        stop = start + len(visit)
        zone = visit[0]
        if (start > 0 and stop < len(frames) and abs(zone) == 1
                and all(value == zone for value in visit)
                and frames[start-1] * zone < 0 and frames[stop] * zone < 0):
            events.append(dict(entry=start+1, returned=stop+1, peak_zone=zone,
                               before_entry_zone=frames[start-1]))
        start = stop
    return events


def locate(root=ROOT):
    sealed = verified_json(root / 'receipt.json', RECEIPT)
    if manifest(root) != sealed:
        raise ValueError('Trajectory or reference differs from the sealed receipt')
    score = verified_json(root / 'score.json', SCORE)
    result = []
    for batch, rules in [('initial', ('baseline',)), ('replication', ('baseline', 'slow_clock'))]:
        base = root / batch
        blind = {r['token']: r for r in rows(base / 'blind.jsonl')}
        own = [r for r in rows(base / 'references.jsonl') if r['arm'] == 'own']
        for rule in rules:
            total = 0
            for ref in sorted(own, key=lambda r: (r['pair'], r['target'])):
                target = ref['target']
                states = unpack(blind[ref['token']]['states'][rule])
                oriented = [-v for v in states] if target else states
                events = shallow_returns(oriented)
                if len(events) != own_unit(states, target)['returned_shallow']:
                    raise ValueError(f"Event list disagrees with the original counter for {ref['token']}")
                total += len(events)
                result.append(dict(batch=batch, rule=rule, pair=ref['pair'], target='AB'[target],
                                   token=ref['token'], peak_depth_open_interval=[0, PRIMARY],
                                   events=events))
            published = score['batches'][batch]['means'][rule]
            if len(own) != published['n'] or total != published['n'] * published['returned_shallow']:
                raise ValueError('Shallow counts disagree with the published score')
    return result


if __name__ == '__main__':
    for row in locate():
        print(json.dumps(row, separators=(',', ':'), allow_nan=False))
