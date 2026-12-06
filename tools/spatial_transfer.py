"""Evaluate the original spatial recall models on experiment 2 without refitting to it."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from tools.recognition import predict
from tools.recognition_objects import crossed_interval
from tools.spatial_recall import (
    CHANNELS, LOCK, cue_features, first_presentations, measure, pinned_file, read_person, side,
    source_file,
)

TARGET_LOCK = Path(__file__).with_name("spatial-transfer-sources.json")
SOURCE_RESULT = LOCK.parents[1] / "docs" / "spatial-recall-result.json"
TARGET_CHANNELS = [{"T5": "P7", "T6": "P8"}.get(c, c) for c in CHANNELS]
MODELS = ("posterior_alpha", "ocular", "ocular_plus_posterior")


def training_data(cache, source, fetch):
    specs = json.loads(LOCK.read_text())
    cache.mkdir(parents=True, exist_ok=True)
    rows = []
    for person in source["train_people"]:
        session = read_person(source_file(cache, person, specs[str(person)], fetch))
        keep = np.isin(session["names"], source["train_items"])
        rows.append((session["target"][keep], {k: session["features"][k][keep] for k in MODELS[:2]}))
    y = np.concatenate([v[0] for v in rows])
    if np.bincount(y, minlength=2).tolist() != source["train_counts"]:
        raise ValueError("Training class counts differ from the original split")
    return y, {k: np.vstack([v[1][k] for v in rows]) for k in MODELS[:2]}


def trial_selection(names, condition, angles, artifact, held_items):
    if not np.isin(condition, [1, 2]).all() or not np.isin(artifact, [0, 1]).all():
        raise ValueError("Unexpected condition or artifact flag")
    recall = np.flatnonzero(condition == 2)
    first = recall[first_presentations(names[recall])]
    selected = first[np.isin(names[first], held_items)]
    if set(names[selected]) != set(held_items):
        raise ValueError("Missing first recall of a held-out item")
    clean = selected[artifact[selected] == 0]
    keep = clean[side(angles[clean]) >= 0]
    counts = dict(recorded=len(names), retrieval=len(recall), first_retrieval=len(first),
                  held_first=len(selected), first_artifact=len(selected) - len(clean),
                  clean_on_boundary=len(clean) - len(keep), included=len(keep))
    return keep, counts


def paired_window(data, trials, channels, times, start, stop):
    samples = np.flatnonzero((times >= start) & (times < stop))
    if not np.array_equal(times[samples], np.arange(start, stop, 2)) or len(samples) % 2:
        raise ValueError("Expected a complete 500 Hz window")
    wave = data[np.ix_(trials, channels, samples)]
    return wave.reshape(len(trials), len(channels), len(samples) // 2, 2).mean(axis=-1)


def target_files(cache, person, specs, fetch):
    def load(kind, variable):
        path = pinned_file(cache / f"{person}_{kind}.mat", specs[kind], fetch, "5v8e6")
        return loadmat(path, simplify_cells=True, variable_names=[variable])[variable]

    return load("Behavior", "beh"), load("EEG_Data", "eeg")


def target_grid(eeg, n, person):
    labels = list(eeg["chanLabels"])
    times = np.arange(eeg["preTime"], eeg["postTime"] + 1, eeg["rateAcq"])
    if (not np.array_equal(times, np.arange(-800, 2252, 2))
            or eeg["data"].shape != (n, len(labels), len(times))
            or len(set(labels)) != len(labels) or not set(TARGET_CHANNELS) <= set(labels)):
        raise ValueError(f"Unexpected EEG dimensions, clock or electrodes for subject {person}")
    return labels, times


def read_target(cache, person, specs, fetch, source):
    beh, eeg = target_files(cache, person, specs, fetch)
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    angles, clicks, errors = (np.asarray(beh[k], dtype=float) for k in ("presented", "reported", "err"))
    condition, artifact = beh["cond"], eeg["artifactIndCleaned"]
    n = len(names)
    labels, times = target_grid(eeg, n, person)
    if any(v.shape != (n,) for v in (angles, clicks, errors, condition, artifact)):
        raise ValueError(f"Unaligned behavior and EEG for subject {person}")
    behavior_mask = beh["artInd"]
    if behavior_mask.shape != (n,) or not np.isin(behavior_mask, [0, 1]).all():
        raise ValueError(f"Unexpected behavior-file artifact mask for subject {person}")
    if not (np.isfinite(angles) & (angles >= 0) & (angles <= 360)).all():
        raise ValueError(f"Invalid studied angle for subject {person}")
    valid = (condition == 2) & (clicks >= 0) & (clicks <= 360) & np.isfinite(errors)
    if not np.allclose((clicks[valid] - angles[valid] - errors[valid] + 180) % 360, 180):
        raise ValueError(f"Response error differs from signed angle difference for subject {person}")
    catalog = set(names)
    held = sorted(catalog.intersection(source["test_items"]))
    if (len(catalog) != 80 or len(held) != 41 or len(catalog.intersection(source["train_items"])) != 39
            or set(held).intersection(source["train_items"]) or len(set(zip(names, angles % 360))) != 80):
        raise ValueError("Stimulus identities or object-location pairings differ from the protocol")
    if not np.isin(condition, [1, 2]).all() or not np.isin(artifact, [0, 1]).all():
        raise ValueError(f"Unexpected condition or EEG artifact flag for subject {person}")
    return dict(names=names, condition=condition, angles=angles, clicks=clicks, artifact=artifact,
                behavior_mask=behavior_mask, held=held, data=eeg["data"], times=times,
                channels=[labels.index(c) for c in TARGET_CHANNELS])


def target_features(record, trials):
    channels = record["channels"]
    cue = paired_window(record["data"], trials, channels, record["times"], 400, 1200)
    baseline = paired_window(record["data"], trials, channels[8:], record["times"], -200, 0)
    return cue_features(cue, baseline)


def target_session(cache, person, specs, fetch, source):
    r = read_target(cache, person, specs, fetch, source)
    inputs = (r["names"], r["condition"], r["angles"])
    keep, counts = trial_selection(*inputs, r["artifact"], r["held"])
    # The published analysis uses the EEG flag when the two files disagree.
    counts["artifact_flag_disagreements_all_trials"] = int(np.count_nonzero(r["artifact"] != r["behavior_mask"]))
    alternate, _ = trial_selection(*inputs, r["behavior_mask"], r["held"])
    counts["different_inclusions_using_behavior_mask"] = len(np.setxor1d(keep, alternate))
    return dict(names=r["names"][keep], target=side(r["angles"][keep]), reported=side(r["clicks"][keep]),
                indices=keep, counts=counts, features=target_features(r, keep), held=r["held"])


def frozen_predictions(train_x, train_y, test_x):
    def model_features(x):
        return dict(x, ocular_plus_posterior=np.column_stack([x["ocular"], x["posterior_alpha"]]))
    train, test = model_features(train_x), model_features(test_x)
    return {k: predict(train[k], train_y, test[k]) for k in MODELS}


def run(source_cache, target_cache, fetch=False):
    source = json.loads(SOURCE_RESULT.read_text())
    train_y, train_x = training_data(source_cache, source, fetch)
    specs = json.loads(TARGET_LOCK.read_text())
    people = sorted(map(int, specs))
    if len(people) != 24:
        raise ValueError("Expected the published experiment 2 cohort")
    target_cache.mkdir(parents=True, exist_ok=True)
    sessions = [target_session(target_cache, p, specs[str(p)], fetch, source) for p in people]
    held = sessions[0]["held"]
    if any(s["held"] != held for s in sessions):
        raise ValueError("Participant held-out catalogs differ")
    ids = np.concatenate([np.full(len(s["target"]), p) for p, s in zip(people, sessions)])
    names, y, clicks, indices = (np.concatenate([s[k] for s in sessions])
                                  for k in ("names", "target", "reported", "indices"))
    test_x = {k: np.vstack([s["features"][k] for s in sessions]) for k in MODELS[:2]}
    preds = frozen_predictions(train_x, train_y, test_x)
    strata = dict.fromkeys(held, "ring")
    scores = {}
    for k, pred in preds.items():
        scores[k] = measure(y, pred, ids)
        scores[k]["crossed_interval"] = crossed_interval(y, pred, ids, names, strata, held)
    diff = scores["ocular_plus_posterior"]["macro_balanced_accuracy"] - scores["ocular"]["macro_balanced_accuracy"]
    paired = crossed_interval(y, preds["ocular_plus_posterior"], ids, names, strata, held,
                              baseline_predictions=preds["ocular"])
    valid = clicks >= 0
    wrong = valid & (clicks != y)
    main = preds["posterior_alpha"]
    behavior = dict(valid_responses=int(valid.sum()), correct_side=int((valid & (clicks == y)).sum()),
                    prediction_agrees_with_click=int((valid & (main == clicks)).sum()),
                    wrong_side_clicks=int(wrong.sum()), prediction_follows_target_on_error=int((wrong & (main == y)).sum()),
                    prediction_follows_click_on_error=int((wrong & (main == clicks)).sum()))
    report = dict(training_dataset="Sutterer et al. 2019, experiment 1", test_dataset="Experiment 2, same-day retrieval",
                  class_order=source["class_order"], train_people=source["train_people"], train_counts=source["train_counts"],
                  test_people=people, test_items=held, test_counts=np.bincount(y, minlength=2).tolist(),
                  audit={p: s["counts"] for p, s in zip(people, sessions)}, models=scores,
                  ocular_plus_posterior_minus_ocular=dict(delta=diff, crossed_paired=paired), behavior=behavior)
    return report, zip(ids, names, indices, y, clicks, *(preds[k] for k in MODELS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_cache", type=Path, help="experiment 1 MAT files")
    parser.add_argument("target_cache", type=Path, help="experiment 2 MAT files")
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing or damaged pinned input files")
    parser.add_argument("--predictions", type=Path, help="write one row per retained recall trial")
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Choose different summary and prediction paths")
    result, records = run(args.source_cache, args.target_cache, args.fetch)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["subject", "object", "source_index_zero_based", "true_side", "clicked_side", *MODELS])
            writer.writerows(records)
