"""Compare transfer of an explicitly reported and an EEG-inferred recall detail."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

from engram.cartridge import atomic_write
from tools.recognition import apply_ridge, fit_ridge
from tools.recognition_objects import crossed_interval
from tools.spatial_recall import LOCK, item_split, measure, measured_features, read_epochs, source_file
from tools.wave_archive import encode, nor_roundtrip

FEATURES = ("posterior_alpha", "ocular", "before_cue")
MAIN = FEATURES[0]


def dump(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def collect(cache, fetch):
    specs = json.loads(LOCK.read_bytes())
    people = sorted(map(int, specs))
    if len(people) != 27:
        raise ValueError("Expected the published 27-participant cohort")
    cache.mkdir(parents=True, exist_ok=True)
    train_features = {k: [] for k in FEATURES}
    train_labels, held = [], []
    catalog = None
    for i, person in enumerate(people):
        spec = specs[str(person)]
        trials, wave, times = read_epochs(source_file(cache, person, spec, fetch))
        names = set(trials["pairings"])
        if catalog is None:
            catalog = names
            train_items, test_items = item_split(catalog)
        elif names != catalog:
            raise ValueError("Unexpected stimulus vocabulary")
        training = i < 18
        selected = np.isin(trials["names"], train_items if training else test_items)
        if training:
            selected &= trials["reported"] >= 0
        values = wave[selected]
        features = measured_features(values, times)
        reports = trials["reported"][selected]
        if training:
            train_labels.extend(reports)
            for k in FEATURES:
                train_features[k].extend(features[k])
        else:
            keys = trials["source_indices"][selected].tolist()
            window = values[:, :8, :][:, :, (times >= 400) & (times < 1200)]
            packet = encode(window, keys, person, spec["sha256"], "deflate")
            held.append(dict(person=person, keys=keys, features=features, eeg=packet,
                             objects=trials["names"][selected], target=trials["target"][selected],
                             reports=reports))
    labels = np.asarray(train_labels)
    models = {k: fit_ridge(np.asarray(x), labels) for k, x in train_features.items()}
    return held, models, labels, test_items


def deliver(kind, payload, session, model_path=None):
    packet = nor_roundtrip(payload)
    command = [sys.executable, "-m", "tools.memory_receiver", kind]
    if model_path:
        command.extend(["--model", str(model_path.resolve())])
    # Only waveform + training model, or the separate reported-side packet, reach the reader.
    reply = subprocess.run(command, cwd=Path(__file__).resolve().parents[1], input=packet,
                           stdout=subprocess.PIPE, check=True)
    row = json.loads(reply.stdout)
    if (row["source"] != kind or row["subject"] != session["person"]
            or row["source_trial_zero_based"] != session["keys"]):
        raise ValueError("Receiver returned a different subject or trial sequence")
    return np.asarray(row["sides"]), packet


def score(y, choice, people, objects, items, baseline=None):
    valid = (y >= 0) & (choice >= 0)
    y, choice, people, objects = [a[valid] for a in (y, choice, people, objects)]
    metric = measure(y, choice, people)
    per_person = metric["macro_balanced_accuracy"]
    if baseline is not None:
        baseline = baseline[valid]
        per_person -= measure(y, baseline, people)["macro_balanced_accuracy"]
    interval = crossed_interval(y, choice, people, objects, dict.fromkeys(items, "ring"),
                                items, baseline_predictions=baseline)
    if baseline is not None:
        return dict(delta=per_person, ci95=interval["percentile_95"])
    return dict(macro=per_person, ci95=interval["percentile_95"],
                hits=int((choice == y).sum()), scored=len(y))


def run(cache, fetch=False, example=None):
    held, models, train, items = collect(cache, fetch)
    model_blob = dump({k: v.tolist() for k, v in models[MAIN].items()})
    received = {k: [] for k in (*FEATURES, "report")}
    changed = {"eeg": 0, "report": 0}
    with TemporaryDirectory() as tmp:
        model_path = Path(tmp) / "model.json"
        atomic_write(model_path, model_blob)
        for i, session in enumerate(held):
            feature = session["features"]
            expected = apply_ridge(models[MAIN], feature[MAIN])
            decoded, eeg = deliver("eeg", session["eeg"], session, model_path)
            reports = session["reports"]
            outgoing = dump(dict(schema="reported-location/1", subject=session["person"],
                                 source_trial_zero_based=session["keys"], sides=reports.tolist()))
            expressed, explicit = deliver("report", outgoing, session)
            changed["eeg"] += int((decoded != expected).sum())
            changed["report"] += int((expressed != reports).sum())
            received[MAIN].extend(decoded)
            received["report"].extend(expressed)
            for k in FEATURES[1:]:
                received[k].extend(apply_ridge(models[k], feature[k]))
            if example is not None and i == 0:
                cues = dump(dict(subject=session["person"], source_trial_zero_based=session["keys"],
                                 objects=session["objects"].tolist()))
                for name, payload in [("eeg.zip", eeg), ("reported.json", explicit),
                                      ("model.json", model_blob), ("cues.json", cues)]:
                    atomic_write(example / name, payload)
    if any(changed.values()):
        raise ValueError(f"Transport changed receiver output: {changed}")
    views = {k: np.asarray(v) for k, v in received.items()}
    people = np.concatenate([np.full(len(s["keys"]), s["person"]) for s in held])
    objects, truth, reports = [np.concatenate([s[k] for s in held]) for k in ("objects", "target", "reports")]
    by_report = {k: score(reports, v, people, objects, items) for k, v in views.items()}
    by_study = {k: score(truth, views[k], people, objects, items) for k in (MAIN, "report")}
    deltas = {k: score(reports, views[MAIN], people, objects, items, views[k]) for k in FEATURES[1:]}
    wrong = (reports >= 0) & (reports != truth)
    passed = by_report[MAIN]["ci95"][0] > .5 and all(s["ci95"][0] > 0 for s in deltas.values())
    return dict(train_people=18, train_side_counts=np.bincount(train, minlength=2).tolist(),
                test_people=len(held), test_items=len(items), test_trials=len(truth),
                unknown_reports=int((reports < 0).sum()), transmission_changes=changed,
                against_report=by_report, against_studied=by_study, paired_controls=deltas,
                wrong_side_report=dict(count=int(wrong.sum()), eeg_follows_report=int(
                    (views[MAIN][wrong] == reports[wrong]).sum())), extra_content_supported=passed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true")
    parser.add_argument("--example-dir", type=Path)
    args = parser.parse_args()
    atomic_write(args.output, dump(run(args.cache, args.fetch, args.example_dir)))
