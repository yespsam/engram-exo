"""Decode the cued side during encoding and compare against simultaneous EOG."""
import argparse
import csv
import json
from pathlib import Path

import numpy as np

from tools.recognition import predict
from tools.recognition_objects import crossed_interval
from tools.spatial_calibration import combine, session
from tools.spatial_recall import measure
from tools.spatial_transfer import SOURCE_RESULT, TARGET_LOCK, paired_window, target_features

PAIRS = (("posterior_alpha", "ocular"), ("early_scalp", "early_ocular"))
SIGNALS = ("posterior_alpha", "ocular", "early_scalp", "early_ocular")


def encoding_features(record, trials):
    result = target_features(record, trials)
    result.update(early_features(record, trials))
    return result


def early_features(record, trials, *, window_start=100):
    """Three ordered 100 ms voltage bins, always relative to the pre-cue baseline."""
    scalp, ocular = voltage_bins(record, trials, range(window_start, window_start + 300, 100))
    return dict(early_scalp=scalp, early_ocular=ocular)


def voltage_bins(record, trials, starts):
    """Ordered baseline-corrected 100 ms bins, flattened with channels varying fastest."""
    def mean_voltage(start, stop):
        times = record["times"]
        if times[1] - times[0] == 4:
            samples = np.flatnonzero((times >= start) & (times < stop))
            if not np.array_equal(times[samples], np.arange(start, stop, 4)):
                raise ValueError("Expected a complete 250 Hz window")
            return record["data"][np.ix_(trials, record["channels"], samples)].mean(axis=-1)
        window = paired_window(record["data"], trials, record["channels"], record["times"], start, stop)
        return window.mean(axis=-1)

    baseline = mean_voltage(-200, 0)
    scalp, ocular = [], []
    for start in starts:
        voltage = mean_voltage(start, start + 100) - baseline
        scalp.append(voltage[:, :8:2] - voltage[:, 1:8:2])
        ocular.append(voltage[:, 8:])
    result = np.column_stack(scalp), np.column_stack(ocular)
    if not all(np.isfinite(v).all() for v in result):
        raise ValueError("Non-finite features in an included trial")
    return result


def meets_visual_target(accuracy, lower_accuracy, lower_gain):
    return bool(accuracy >= 0.60 and lower_accuracy > 0.50 and lower_gain > 0)


def run(cache, fetch=False, *, recall_transfer=False):
    source = json.loads(SOURCE_RESULT.read_text())
    specs = json.loads(TARGET_LOCK.read_text())
    people = sorted(map(int, specs))
    if len(people) != 24:
        raise ValueError("Expected the published cohort of 24")
    excluded = [7, 18, 25] if recall_transfer else []
    people = [p for p in people if p not in excluded]
    signals = ("early_scalp", "early_ocular") if recall_transfer else SIGNALS
    pairs = (("early_scalp", "early_ocular"),) if recall_transfer else PAIRS
    repetition = 9 if recall_transfer else 7
    cache.mkdir(parents=True, exist_ok=True)
    audits, outputs = {}, []
    held = None
    for person in people:
        train, test, audit, items = session(cache, person, specs[str(person)], fetch, source,
                                            trial_condition=1, test_condition=2 if recall_transfer else 1,
                                            test_repetition=repetition,
                                            features=early_features if recall_transfer else encoding_features)
        if held is not None and items != held:
            raise ValueError("Held-out pictures differ between participants")
        held = items
        out = {k: test[k] for k in ("target", "click", "item", "subject", "indices")}
        for k in signals:
            out[k] = predict(train[k], train["target"], test[k])
        outputs.append(out)
        audits[person] = audit
    table = combine(outputs)
    y, ids, items = (table[k] for k in ("target", "subject", "item"))
    strata = dict.fromkeys(held, "ring")
    scores = {}
    for k in (*signals, "click"):
        s = measure(y, table[k], ids)
        scores[k] = dict(accuracy=s["macro_balanced_accuracy"], confusion=s["pooled_confusion"],
                         interval=crossed_interval(y, table[k], ids, items, strata, held))
    contrasts = {}
    for scalp, eye in pairs:
        gain = scores[scalp]["accuracy"] - scores[eye]["accuracy"]
        ci = crossed_interval(y, table[scalp], ids, items, strata, held, baseline_predictions=table[eye])
        lower_accuracy = scores[scalp]["interval"]["percentile_95"][0]
        lower_gain = ci["percentile_95"][0]
        contrast = dict(ocular_model=eye, gain=gain, paired_interval=ci)
        if recall_transfer:
            contrast["supports_recall_transfer"] = bool(lower_accuracy > .5 and lower_gain > 0)
        else:
            contrast["passes_visible_target"] = meets_visual_target(scores[scalp]["accuracy"], lower_accuracy, lower_gain)
        contrasts[scalp] = contrast
    totals = {phase: {k: sum(a[phase][k] for a in audits.values()) for k in audits[people[0]][phase]}
              for phase in ("train", "test")}
    dataset = "Sutterer et al. 2019 experiment 2, encoding (condition 1)"
    if recall_transfer:
        dataset += " to hidden-location retrieval (condition 2)"
    report = dict(dataset=dataset,
                  calibration_repetitions=list(range(1, 7)), test_repetition=repetition, class_order=source["class_order"],
                  test_items=held, counts=totals, participant_counts=audits,
                  test_per_side=np.bincount(y, minlength=2).tolist(), scores=scores, contrasts=contrasts)
    if recall_transfer:
        report["excluded_no_ninth_retrieval"] = excluded
    return report, zip(ids, items, table["indices"], y, table["click"], *(table[k] for k in signals))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path, help="experiment 2 MAT files")
    parser.add_argument("output", type=Path)
    parser.add_argument("--recall-transfer", action="store_true", help="apply the early visual models to ninth recalls")
    parser.add_argument("--fetch", action="store_true", help="download missing or damaged MAT inputs")
    parser.add_argument("--predictions", type=Path, help="one row per evaluated trial")
    args = parser.parse_args()
    if args.predictions and args.output.resolve() == args.predictions.resolve():
        parser.error("Choose distinct output files")
    result, rows = run(args.cache, args.fetch, recall_transfer=args.recall_transfer)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            models = [name for name in result["scores"] if name != "click"]
            writer.writerow(["subject", "object", "source_index_zero_based", "true_side", "clicked_side", *models])
            writer.writerows(rows)
