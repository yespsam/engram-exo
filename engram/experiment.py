"""Fixed-window, descriptive ERP measurement. Stimulus labels come from the task."""
from array import array
import csv
import math
import random
from statistics import mean

from .cartridge import CAPACITY, CUES, Recording


def synthetic(seed=43):
    rng = random.Random(seed)
    rate = 128
    events = [(rate * i, 1 if i % 4 == 0 else 2) for i in range(1, 49)]
    samples = array("f", (rng.gauss(0, 2.3) for _ in range(50 * rate)))
    for index, cue in events:
        if cue == 1:
            for offset in range(rate):
                samples[index+offset] += 7 * math.exp(-((offset/rate-.4)/.085)**2)
    return Recording(0, "seed43:Pz-simulator" if seed == 43 else "sim:Pz", rate, samples, events)


def from_csv(stream, rate, label, source):
    rows = csv.DictReader(stream)
    if rows.fieldnames != ["sample", "uv", "cue"]:
        raise ValueError("expected CSV header sample,uv,cue")
    samples, events = array("f"), []
    by_name = {name: code for code, name in CUES.items()}
    for index, row in enumerate(rows):
        if None in row or not all(isinstance(row[key], str) for key in rows.fieldnames):
            raise ValueError(f"malformed sample row {index}")
        if int(row["sample"]) != index:
            raise ValueError(f"sample gap or duplicate at {index}")
        samples.append(float(row["uv"]))
        if row["cue"]:
            if row["cue"] not in by_name:
                raise ValueError(f"unknown cue at {index}")
            events.append((index, by_name[row["cue"]]))
        if 64 + len(samples)*4 + len(events)*8 > CAPACITY:
            raise ValueError("recording exceeds cartridge capacity")
    return Recording(source, label, rate, samples, events)


def trial_features(record, shift_samples=0):
    # Discrete offsets in half-open time windows at the declared sample rate.
    fs = record.rate
    baseline_start = math.ceil(-.2 * fs)
    start, end = math.ceil(.3 * fs), math.ceil(.6 * fs)
    for index, cue in record.events:
        index += shift_samples
        if index + baseline_start < 0 or index + end > len(record.samples):
            yield cue, None, "edge"
            continue
        epoch = record.samples[index+baseline_start:index+end]
        if max(epoch) - min(epoch) > 150:
            yield cue, None, "peak_to_peak_gt_150uv"
            continue
        baseline = mean(record.samples[index+baseline_start:index])
        yield cue, mean(record.samples[index+start:index+end]) - baseline, None


def epoch_features(record):
    bins = {cue: [] for cue in CUES}
    excluded = {"edge": 0, "peak_to_peak_gt_150uv": 0}
    for cue, value, reason in trial_features(record):
        if reason:
            excluded[reason] += 1
        else:
            bins[cue].append(value)
    return bins, excluded


def measure(record):
    bins, excluded = epoch_features(record)
    averages = {CUES[c]: round(mean(v), 4) if v else None for c, v in bins.items()}
    delta = round(mean(bins[1]) - mean(bins[2]), 4) if all(bins.values()) else None
    return {"kept": {CUES[c]: len(v) for c, v in bins.items()}, "excluded": excluded,
            "mean_uv": averages, "target_minus_standard_uv": delta}
