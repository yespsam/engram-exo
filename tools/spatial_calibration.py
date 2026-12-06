"""Test personal EEG calibration on later recalls of held-out objects."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from tools.recognition import predict
from tools.recognition_objects import crossed_interval
from tools.spatial_recall import measure, side
from tools.spatial_transfer import SOURCE_RESULT, TARGET_LOCK, read_target, target_features

MODELS = ("personal_scalp", "matched_other_scalp", "all_other_scalp", "personal_ocular")


def split_trials(names, condition, train_items, test_items, *, trial_condition=2,
                 test_condition=None, test_repetition=7):
    if set(train_items) & set(test_items):
        raise ValueError("Calibration and evaluation objects overlap")
    if test_condition is None:
        test_condition = trial_condition
    rounds = np.zeros(len(names), dtype=int)
    counts = Counter()
    for i in np.flatnonzero(np.isin(condition, [trial_condition, test_condition])):
        key = (condition[i], names[i])
        counts[key] += 1
        rounds[i] = counts[key]
    if (any(counts[trial_condition, item] < 6 for item in train_items)
            or any(counts[test_condition, item] < test_repetition for item in test_items)):
        raise ValueError("A required presentation is missing")
    early = np.flatnonzero((condition == trial_condition) & np.isin(names, train_items) & (rounds <= 6))
    late = np.flatnonzero((condition == test_condition) & np.isin(names, test_items) & (rounds == test_repetition))
    if early.max() >= late.min():
        raise ValueError("Calibration extends beyond the start of evaluation")
    return early, late, rounds


def session(cache, person, spec, fetch, source, *, trial_condition=2, test_condition=None,
            test_repetition=7, features=target_features):
    record = read_target(cache, person, spec, fetch, source)
    held = record["held"]
    calibration = sorted(set(record["names"]).intersection(source["train_items"]))
    early, late, rounds = split_trials(record["names"], record["condition"], calibration, held,
                                      trial_condition=trial_condition, test_condition=test_condition,
                                      test_repetition=test_repetition)
    target, click = side(record["angles"]), side(record["clicks"])
    audit = {}

    def extract(indices, phase):
        clean = indices[record["artifact"][indices] == 0]
        known = clean[target[clean] >= 0]
        keep = known[click[known] >= 0] if phase == "test" else known
        audit[phase] = dict(candidates=len(indices), artifact=len(indices) - len(clean),
                            unknown_target=len(clean) - len(known), unknown_click=len(known) - len(keep),
                            included=len(keep))
        if set(target[keep]) != {0, 1}:
            raise ValueError(f"Missing left or right {phase} trials for participant {person}")
        return dict(target=target[keep], click=click[keep], subject=np.full(len(keep), person),
                    item=record["names"][keep], indices=keep, repetition=rounds[keep],
                    **features(record, keep))

    train = extract(early, "train")
    test = extract(late, "test")
    return train, test, audit, held


def matched_rows(person, subjects, items, rounds, targets):
    """Match the target person's usable calibration count in each round and class."""
    own = subjects == person
    quotas = Counter(zip(rounds[own], targets[own]))
    candidates = defaultdict(list)
    for i in np.flatnonzero(~own):
        key = f"engram-exo/calibration-v1|{person}|{subjects[i]}|{items[i]}|{rounds[i]}"
        candidates[rounds[i], targets[i]].append((hashlib.sha256(key.encode()).digest(), i))
    selected = []
    for group, count in sorted(quotas.items()):
        available = sorted(candidates[group])
        if len(available) < count:
            raise ValueError(f"Insufficient control trials for participant {person} in group {group}")
        selected.extend(i for _, i in available[:count])
    return np.asarray(selected, dtype=int)


def combine(records):
    return {k: np.concatenate([r[k] for r in records]) for k in records[0]}


def run(cache, fetch=False):
    specs = json.loads(TARGET_LOCK.read_text())
    source = json.loads(SOURCE_RESULT.read_text())
    people = sorted(map(int, specs))
    if len(people) != 24:
        raise ValueError("Expected the original 24 evaluation participants")
    cache.mkdir(parents=True, exist_ok=True)
    sessions = [session(cache, p, specs[str(p)], fetch, source) for p in people]
    held = sessions[0][3]
    if any(s[3] != held for s in sessions):
        raise ValueError("Held-out object vocabularies differ")
    train = combine([s[0] for s in sessions])
    if set(train["item"]) & set(held):
        raise ValueError("Held-out objects present in calibration pool")
    tests = [s[1] for s in sessions]
    audits = {p: s[2] for p, s in zip(people, sessions)}
    for p, test in zip(people, tests):
        own = train["subject"] == p
        matched = matched_rows(p, train["subject"], train["item"], train["repetition"], train["target"])
        for name, rows, feature in (
            ("personal_scalp", own, "posterior_alpha"),
            ("matched_other_scalp", matched, "posterior_alpha"),
            ("all_other_scalp", ~own, "posterior_alpha"),
            ("personal_ocular", own, "ocular"),
        ):
            test[name] = predict(train[feature][rows], train["target"][rows], test[feature])
        audits[p]["matched_donors"] = len(np.unique(train["subject"][matched]))
        audits[p]["matched_trials"] = len(matched)

    test = combine(tests)
    y, ids, items = test["target"], test["subject"], test["item"]
    strata = dict.fromkeys(held, "ring")
    scores = {}
    for k in (*MODELS, "click"):
        summary = measure(y, test[k], ids)
        scores[k] = dict(accuracy=summary["macro_balanced_accuracy"], confusion=summary["pooled_confusion"],
                         interval=crossed_interval(y, test[k], ids, items, strata, held))
    contrasts = {}
    for baseline in ("matched_other_scalp", "personal_ocular"):
        contrasts[baseline] = dict(
            personal_minus_baseline=scores["personal_scalp"]["accuracy"] - scores[baseline]["accuracy"],
            interval=crossed_interval(y, test["personal_scalp"], ids, items, strata, held,
                                      baseline_predictions=test[baseline]))
    supports = (contrasts["matched_other_scalp"]["interval"]["percentile_95"][0] > 0
                and scores["personal_scalp"]["interval"]["percentile_95"][0] > .5)
    totals = {phase: {k: sum(a[phase][k] for a in audits.values()) for k in sessions[0][2][phase]}
              for phase in ("train", "test")}
    report = dict(dataset="Sutterer et al. 2019 experiment 2", calibration_repetitions=list(range(1, 7)),
                  test_repetition=7, class_order=source["class_order"], train_items=sorted(set(train["item"])),
                  test_items=held, counts=totals,
                  participant_counts=audits, test_per_side=np.bincount(y, minlength=2).tolist(), scores=scores,
                  paired_contrasts=contrasts, supports_personal_calibration=bool(supports))
    rows = zip(ids, items, test["indices"], y, test["click"], *(test[k] for k in MODELS))
    return report, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="experiment 2 MAT files")
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true", help="download missing or damaged MAT files")
    parser.add_argument("--predictions", type=Path, help="write one row per test trial")
    args = parser.parse_args()
    if args.predictions and args.output.resolve() == args.predictions.resolve():
        parser.error("Choose distinct output files")
    result, records = run(args.cache, args.fetch)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["subject", "object", "source_index_zero_based", "true_side", "clicked_side", *MODELS])
            writer.writerows(records)
