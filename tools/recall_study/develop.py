"""Development-only selection: every validation subject AND object is held out of its fold."""
import hashlib
import json

import numpy as np
from scipy.special import logsumexp

from tools import early_recall, pulse_alignment as pa, pulse_jitter as pj, temporal_recall
from tools.recognition import apply_ridge, fit_ridge
from . import models as m

DEV = np.flatnonzero((np.abs(m.OFF) <= 200) & (m.OFF % 20 == 0))


def load_training(cache, fetch):
    info, data = early_recall.training_trials(cache, fetch, m.signals)
    frozen = json.loads(temporal_recall.FROZEN.read_text())
    if any(json.loads(json.dumps(v)) != frozen[k] for k, v in info.items()):
        raise ValueError("Original training cohort changed")
    data['subject'] = np.repeat(info['train_people'], [info['training_audit'][p]['included'] for p in info['train_people']])
    return data, frozen


def folds(data):
    p, i = data['subject'], data['item']
    ps, items = np.unique(p), np.unique(i)
    for a in range(4):
        for b in range(2):
            vp, vi = np.isin(p, ps[a::4]), np.isin(i, items[b::2])
            train, val = ~(vp | vi), vp & vi
            if (set(p[train]) & set(p[val])) or (set(i[train]) & set(i[val])):
                raise ValueError('Development fold leakage')
            yield train, val


def metric(weights, values):
    return float(np.sum(weights * values))


def fingerprint(data):
    h = hashlib.sha256()
    for p, item, idx, side in zip(data['subject'], data['item'], data['source_index'], data['target']):
        h.update(f'{p}\t{item}\t{idx}\t{side}\n'.encode())
    return h.hexdigest()


def development(cache, fetch=False):
    data, _ = load_training(cache, fetch)
    w, y = data['trace'], data['target']
    weights = pj.trial_weights(y, data['subject'])
    cv = list(folds(data))
    if not np.all(np.sum([val for _,val in cv], axis=0) == 1):
        raise ValueError('Each training trial needs exactly one held-out prediction')
    cost_loss = {k:0. for k in m.NAMES}
    legacy_error = 0.
    fold_counts = []
    pulse = m.bank()
    for train, val in cv:
        fold_counts.append([int(train.sum()), int(val.sum())])
        z = pa.locator_scores(w[train])
        bg = pa.locator_scores(w[val])
        delta = pa.locator_scores(pulse[DEV])
        obs = bg[:,None,:] + (2*y[val]-1)[:,None,None]*delta
        old = pa.PREFERENCE[np.argmax(np.abs((obs-z.mean(0))/z.std(0))[...,pa.PREFERENCE],axis=-1)]
        legacy_error += metric(weights[val], np.abs(m.OFF[old]-m.OFF[DEV]).mean(1))
        for name in m.NAMES:
            likelihood = m.Likelihood(m.coarse(w[train]), name)
            proj = likelihood.background(w[val])[:,None,:] + (2*y[val]-1)[:,None,None]*likelihood.response(pulse[DEV])
            logtime = m.likelihood_parts(proj, likelihood.cost, 'uniform')[0]
            correct = logtime[:, np.arange(len(DEV)), DEV]
            cost_loss[name] += metric(weights[val], (logsumexp(logtime,axis=-1)-correct).mean(1))
    best_noise = min(cost_loss, key=cost_loss.get)
    errors = {'zero:uniform':float(np.abs(m.OFF[DEV]).mean())}
    errors.update({f'{rule}:{prior}':0. for prior in m.PRIORS for rule in m.TIMES})
    for train,val in cv:
        likelihood = m.Likelihood(m.coarse(w[train]),best_noise)
        proj = likelihood.background(w[val])[:,None,:] + (2*y[val]-1)[:,None,None]*likelihood.response(pulse[DEV])
        for prior in m.PRIORS:
            q = m.posterior(m.likelihood_parts(proj,likelihood.cost,prior)[0])
            for rule in m.TIMES:
                error = np.abs(m.OFF[m.time_index(q,rule)]-m.OFF[DEV]).mean(1)
                errors[f'{rule}:{prior}'] += metric(weights[val],error)
    rule,prior = min(errors,key=errors.get).split(':')
    decoding = {k:0. for k in m.READERS}
    real = {k:0. for k in m.REAL}
    for train,val in cv:
        likelihood = m.Likelihood(m.coarse(w[train]),best_noise)
        model = m.fit_pulse(w[train],y[train])
        sign = (2*y[val]-1)[:,None,None]
        proj = likelihood.background(w[val])[:,None,:] + sign*likelihood.response(pulse[DEV])
        logtime,plus,minus = m.likelihood_parts(proj,likelihood.cost,prior)
        aligned = m.read_grid(w[val],model)[:,None,:] + sign*m.read_grid(pulse[DEV],model,response=True)
        preds,_ = m.read_methods(m.posterior(logtime),plus,minus,aligned,rule)
        for name,scores in preds.items():
            decoding[name] += metric(weights[val], ((scores>=0)==y[val,None]).mean(1))
        fill = m.bins(w[train]).mean(0)
        tr = m.real_features(w[train],likelihood,prior,rule,fill)
        te = m.real_features(w[val],likelihood,prior,rule,fill)
        for name in m.REAL:
            pred = apply_ridge(fit_ridge(tr[name],y[train]),te[name])
            real[name] += metric(weights[val], pred==y[val])
    selected = dict(noise=best_noise,time=rule,prior=prior,reader=max(decoding,key=decoding.get),
                    real=max(real,key=real.get))
    return dict(training_sha256=fingerprint(data), training_trials=len(y), fold_train_val_counts=fold_counts,
                legacy_mae_ms=legacy_error, timing_nll=cost_loss, timing_mae_ms=errors,
                development_simulated=decoding, development_real=real, selected=selected)


if __name__ == '__main__':
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    early_recall.write_json(args.output, development(args.cache, args.fetch))
