"""Run the prospectively specified three-person transfer on the original public files."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools import early_recall
from tools.recognition import fit_ridge, apply_ridge
from tools.recall_study import models
from tools.recall_study.develop import load_training, fingerprint
from tools.recall_study.evaluate import SELECTION
from tools.spatial_recall import pinned_file
from .behavior import read_trials
from .recording import Recording, match_blocks

SOURCES = Path(__file__).with_name('sources.json')


def prepare_models(cache, fetch):
    training, _ = load_training(cache, fetch)
    locked = json.loads(SELECTION.read_text())
    if fingerprint(training) != locked['training_sha256']:
        raise ValueError('Original training fingerprint changed')
    cfg = locked['selected']
    wave, y = training['trace'], training['target']
    noise = models.Likelihood(models.coarse(wave), cfg['noise'])
    fill = models.bins(wave).mean(axis=0)
    def features(w):
        return models.real_features(w, noise, cfg['prior'], cfg['time'], fill)
    feat = features(wave)
    soft = fit_ridge(feat[cfg['real']], y)
    fixed = fit_ridge(feat['fixed'], y)
    eye = fit_ridge(training['ocular'], y)

    mean_missing = wave.mean(axis=0)[:, :1]

    def predict(scalp, ocular):
        missing = np.broadcast_to(mean_missing, (len(scalp), 275, 1))
        f = features(np.concatenate([missing, scalp], axis=2))
        return dict(soft=apply_ridge(soft, f[cfg['real']]), fixed=apply_ridge(fixed, f['fixed']),
                    eye=apply_ridge(eye, ocular))
    return predict


def balance(target, pred):
    if set(target) != {0, 1}:
        return None
    return float(np.mean([(pred[target == side] == side).mean() for side in (0, 1)]))


def verified_outcomes(published, outcomes, allow_trailing_marker=False):
    observed = published[published != 0]
    if np.array_equal(observed, outcomes):
        return len(outcomes)
    # A final unpaired zero is the last cue. Its word has no independent outcome.
    if (allow_trailing_marker and len(published) == 2*len(outcomes)-1
            and np.all(published[::2] == 0) and np.array_equal(published[1::2], outcomes[:-1])):
        return len(outcomes)-1
    raise ValueError('Trial order or response codes differ from the authors’ item ledger')


def subject(files, predict, *, end_ms=1200, readers=('soft', 'fixed', 'eye'),
            allow_trailing_marker=False):
    trials = read_trials(files['program'], files['behavior'])
    published = np.loadtxt(files['outcomes'], dtype=int)
    ledger_count = verified_outcomes(published, [r['outcome'] for r in trials], allow_trailing_marker)
    record = Recording(files['recording'])
    pairs = record.trigger_pairs()
    matched, errors = match_blocks(pairs, record.rate, trials)
    location = [i for i, row in enumerate(trials) if row['target'] is not None]
    verified = [i for i in location if i < ledger_count and trials[i]['consistent']]
    matched_location = [i for i in verified if i in matched]
    slow = [i for i in matched_location if trials[i]['rt'] >= end_ms]
    full_behavior = balance(np.array([trials[i]['target'] for i in matched_location]),
                            np.array([trials[i]['answer'] for i in matched_location]))
    windows = [[], []]
    target, answer = [], []
    for i in slow:
        epochs = [record.epoch(sample, end_ms) for sample in matched[i]]
        if not all(epoch[2] for epoch in epochs):
            continue
        for group, epoch in zip(windows, epochs):
            group.append(epoch[:2])
        target.append(trials[i]['target'])
        answer.append(trials[i]['answer'])
    target = np.asarray(target, dtype=int)
    scores = dict(behavior=balance(target, np.asarray(answer)))
    hits = {}
    for name, group in zip(('cue', 'word'), windows):
        if not group:
            scores[name] = dict.fromkeys(readers)
            continue
        w, e = zip(*group)
        predictions = predict(np.stack(w), np.stack(e))
        scores[name] = {k: balance(target, v) for k, v in predictions.items()}
        hits[name] = {k: [int(np.sum((v == target) & (target == side))) for side in (0, 1)]
                      for k, v in predictions.items()}
    return dict(test_trials=len(trials), ledger_verified=ledger_count, trigger_pairs=len(pairs), matched=len(matched),
                cue_to_word_ms=np.quantile((pairs[:, 1]-pairs[:, 0])*1000/record.rate, [0,.5,1]).tolist(),
                max_interval_residual_ms=float(max(abs(v) for v in errors)),
                old_location=len(location), consistent=len(verified),
                matched_location=len(matched_location), matched_behavior=full_behavior,
                rt_at_least_400=sum(trials[i]['rt'] >= 400 for i in matched_location),
                slow_before_artifacts=len(slow),
                kept_by_side=np.bincount(target, minlength=2).tolist(),
                behavior_hits=[int(np.sum((target == side) & (np.asarray(answer) == side))) for side in (0,1)],
                hits=hits, scores=scores)


def run(training, cache, output, fetch=False):
    cache.mkdir(parents=True, exist_ok=True)
    predict = prepare_models(training, fetch)
    subjects = {}
    for participant, specs in json.loads(SOURCES.read_text()).items():
        files = {k: pinned_file(cache/spec['name'], spec, fetch, 'nmxv2') for k,spec in specs.items()}
        subjects[participant] = subject(files, predict)
    eligible = [s['scores'] for s in subjects.values() if min(s['kept_by_side']) > 0]
    if not eligible:
        raise ValueError('No participant has both classes')
    mean = {a: {k: float(np.mean([s[a][k] for s in eligible])) for k in ('soft','fixed','eye')}
            for a in ('word','cue')}
    mean['behavior'] = float(np.mean([s['behavior'] for s in eligible]))
    output.parent.mkdir(parents=True, exist_ok=True)
    early_recall.write_json(output, dict(subjects=subjects, eligible_people=len(eligible), mean=mean))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('training','cache','output'):
        parser.add_argument(arg, type=Path)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    run(args.training, args.cache, args.output, args.fetch)
