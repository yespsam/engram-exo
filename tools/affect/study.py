"""Evaluate film-level affect transfer and verify one simulated NOR bank per participant."""
import argparse
import json
from pathlib import Path

import numpy as np

from engram.affect import DIMENSIONS, image, replay
from engram.cartridge import atomic_write
from .dens import RATE, load


def held_out_predictions(rows, targets):
    person = targets[0]['person']
    films = {r['film'] for r in targets}
    if any(r['person'] != person for r in targets):
        raise ValueError('Targets must share a participant')
    train = [r for r in rows if r['person'] != person and r['film'] not in films]
    if len(train) < 2:
        raise ValueError('Insufficient independent training rows')
    y = np.asarray([r['y'] for r in train])
    center = y.mean(axis=0)
    preds = {'training_mean': np.tile(center, (len(targets), 1))}
    for field in ('eeg', 'pre'):
        x = np.stack([r[field] for r in train])
        mean, scale = x.mean(axis=0), x.std(axis=0)
        scale[scale < 1e-12] = 1
        z = (x-mean)/scale
        weights = np.linalg.solve(z.T @ z + np.eye(z.shape[1]), z.T @ (y-center))
        test = (np.stack([r[field] for r in targets])-mean)/scale
        preds[field] = np.clip(center + test @ weights, 1, 9)
    return preds


def direction_hits(actual, estimated):
    actual, estimated = np.sign(actual), np.sign(estimated)
    changed = actual != 0
    hits = np.where(estimated == 0, .5, estimated == actual)
    return changed.astype(int), np.where(changed, hits, 0.)


def evaluate(rows, people):
    scores, estimates = {}, {}
    for person in people:
        group = sorted((r for r in rows if r['person'] == person), key=lambda r: r['index'])
        errors = {k: [] for k in ('eeg', 'pre', 'training_mean')}
        hits = {k: np.zeros(2) for k in ('eeg', 'pre')}
        changes = np.zeros(2, dtype=int)
        pairs = 0
        for r in group:
            preds = held_out_predictions(rows, [r])
            estimates[(person, r['index'])] = (preds['eeg'][0].tolist(), r['segment_sha256'])
            for k, v in preds.items():
                errors[k].append(abs(v[0]-r['y']))
        for a, b in zip(group, group[1:]):
            if b['index'] != a['index']+1:
                continue
            preds = held_out_predictions(rows, [a, b])
            actual = np.subtract(b['y'], a['y'])
            pairs += 1
            changes += (actual != 0)
            for k in hits:
                _, credited = direction_hits(actual, preds[k][1]-preds[k][0])
                hits[k] += credited
        scores[person] = {}
        for d, dim in enumerate(DIMENSIONS):
            scores[person][dim] = dict(
                clips=len(group), adjacent_pairs=pairs, changes=int(changes[d]),
                unchanged=pairs-int(changes[d]),
                mae={k: float(np.mean(np.asarray(v)[:, d])) if v else None for k, v in errors.items()},
                direction={k: float(v[d]/changes[d]) if changes[d] else None for k, v in hits.items()},
                credited_hits={k: float(v[d]) for k, v in hits.items()})
    summary = {}
    for dim in DIMENSIONS:
        participants = [s[dim] for s in scores.values()]
        metrics = {}
        for kind, keys in [('mae', ('eeg','pre','training_mean')), ('direction', ('eeg','pre'))]:
            metrics[kind] = {}
            for k in keys:
                values = [s[kind][k] for s in participants if s[kind][k] is not None]
                metrics[kind][k] = float(np.mean(values)) if values else None
        summary[dim] = dict(**metrics, changes=sum(s['changes'] for s in participants),
                            unchanged=sum(s['unchanged'] for s in participants),
                            people_direction=sum(s['changes'] > 0 for s in participants))
    return scores, estimates, summary


def archive(person, events, estimates, directory):
    session = dict(dataset='OpenNeuro ds003751', person=person, dimensions=list(DIMENSIONS),
                   scale=[1, 9], sample_rate_hz=RATE, rating_scope='whole-film',
                   rating_source='DENS post-film participant self-report, matched by film identifier',
                   estimate_source='ENGRAM//EXO DENS spectral ridge v1, participant and film held out',
                   estimate_window_seconds=[2, 6], individual_uncertainty='uncalibrated', events=[])
    for row in events:
        if row['person'] != person:
            continue
        values, sha = estimates.get((person, row['index']), ([None, None], None))
        session['events'].append(dict(index=row['index'], onset_sample=row['start'], film=row['film'],
                                      self_report=row['y'], eeg_estimate=values, window_sha256=sha))
    bank = directory/(person+'.nor')
    atomic_write(bank, image(session))
    if replay(bank.read_bytes()) != session:
        raise ValueError('Timeline changed after simulated chip readback')
    return dict(events=len(session['events']), complete_self_reports=sum(
        None not in e['self_report'] for e in session['events']), estimated=sum(
        None not in e['eeg_estimate'] for e in session['events']), verified=True)


def run(cache, banks, output, fetch=False):
    rows, audit, timeline = load(cache, fetch)
    scores, estimates, summary = evaluate(rows, audit)
    archives = {p: archive(p, timeline, estimates, banks) for p in audit}
    result = dict(dataset='ds003751', audit=audit, by_person=scores, summary=summary, archives=archives)
    atomic_write(output, (json.dumps(result, indent=2, allow_nan=False)+'\n').encode())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('cache', 'banks', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    run(args.cache, args.banks, args.output, args.fetch)
