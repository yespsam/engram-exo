"""External test of the previously frozen 100–400 ms recall and eye classifiers."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from tools.early_recall import FROZEN, write_json
from tools.recognition import apply_ridge
from tools.spatial_recall import pinned_file
from .pilot import subject


def prepare_models():
    frozen = json.loads(FROZEN.read_text())['models']
    models = {k: {n: np.asarray(v) for n, v in model.items()} for k, model in frozen.items()}

    def predict(scalp, eyes):
        present = scalp.reshape(-1, 3, 25, 3).mean(axis=2)
        model = models['early_scalp']
        missing = np.broadcast_to(model['mean'].reshape(3, 4)[:, :1], (*present.shape[:2], 1))
        features = np.concatenate((missing, present), axis=2).reshape(-1, 12)
        return dict(scalp=apply_ridge(model, features), eye=apply_ridge(models['early_ocular'], eyes))

    return predict


def run(cache, output, fetch=False):
    cache.mkdir(parents=True, exist_ok=True)
    specs = json.loads(Path(__file__).with_name('short-sources.json').read_text())
    predict = prepare_models()
    scores = {}
    for person, sources in specs.items():
        files = {k: pinned_file(cache/s['name'], s, fetch, 'nmxv2') for k, s in sources.items()}
        scores[person] = subject(files, predict, end_ms=400, readers=('scalp', 'eye'),
                                 allow_trailing_marker=(person == '4'))
    valid = [s['scores'] for s in scores.values() if min(s['kept_by_side']) > 0]
    if not valid:
        raise ValueError('No evaluable participants')
    mean = {a: {k: float(np.mean([s[a][k] for s in valid])) for k in ('scalp','eye')}
            for a in ('cue','word')}
    mean['behavior'] = float(np.mean([s['behavior'] for s in valid]))
    output.parent.mkdir(parents=True, exist_ok=True)
    write_json(output, dict(model_sha256=hashlib.sha256(FROZEN.read_bytes()).hexdigest(),
                            end_ms=400, subjects=scores, eligible_people=len(valid), mean=mean))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cache', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    run(args.cache, args.output, args.fetch)
