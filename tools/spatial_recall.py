"""Predict the studied side of a centrally cued object on the following day."""
import argparse
import csv
import hashlib
import json
import os
import shutil
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from scipy.io import loadmat

from tools.recognition import individual, predict
from tools.recognition_objects import crossed_interval

LOCK = Path(__file__).with_name("spatial-recall-sources.json")
CHANNELS = ["PO3", "PO4", "P3", "P4", "O1", "O2", "T5", "T6", "HEOG", "VEOG"]
CLASSES = ["left", "right"]


def verified(path, spec):
    if not path.is_file() or path.stat().st_size != spec["bytes"]:
        return False
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2 ** 20), b""):
            h.update(block)
    return h.hexdigest() == spec["sha256"]


def source_file(cache, person, spec, fetch):
    return pinned_file(cache / f"{person}_Data_120.mat", spec, fetch, "r5wsf")


def pinned_file(path, spec, fetch, node):
    if verified(path, spec):
        return path
    if not fetch:
        raise ValueError(f"{path.name} is missing or does not match SHA-256. Use --fetch.")
    file_id = spec.get("id") or spec["url"].rstrip("/").rsplit("/", 1)[-1]
    mirror = f"https://files.osf.io/v1/resources/{node}/providers/osfstorage/{file_id}"
    for attempt, url in enumerate((spec["url"], mirror, spec["url"] + "?source=engram-exo")):
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            temp = Path(tmp.name)
        try:
            with urlopen(url, timeout=90) as src, temp.open("wb") as dst:
                shutil.copyfileobj(src, dst, length=2 ** 20)
            if not verified(temp, spec):
                raise ValueError(f"Downloaded bytes differ for {path.name}")
            os.replace(temp, path)
            return path
        except (OSError, IncompleteRead, ValueError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
        finally:
            temp.unlink(missing_ok=True)


def side(angles):
    """0 left, 1 right, -1 missing or on the vertical boundary. Zero degrees points right."""
    a = np.asarray(angles, dtype=float)
    valid = np.isfinite(a) & (a >= 0) & (a <= 360)
    result = np.full(a.shape, -1, dtype=int)
    result[valid & (a > 90) & (a < 270)] = 0
    result[valid & ((a < 90) | (a > 270))] = 1
    return result


def first_presentations(names):
    _, first = np.unique(names, return_index=True)
    return np.sort(first)


def log_alpha(x):
    if x.shape[-1] != 200:
        raise ValueError("Expected exactly 800 ms of data at 250 Hz")
    centered = x - x.mean(axis=-1, keepdims=True)
    spectrum = np.fft.rfft(centered * np.hanning(200), n=250, axis=-1)
    power = (np.abs(spectrum[..., 8:13]) ** 2).sum(axis=-1)
    if not (np.isfinite(power) & (power > 0)).all():
        raise ValueError("Invalid alpha power in an included trial")
    return np.log(power)


def cue_features(cue, eye_baseline):
    post = log_alpha(cue)
    eye_mean = cue[:, 8:].mean(axis=-1) - eye_baseline.mean(axis=-1)
    if not np.isfinite(eye_mean).all():
        raise ValueError("Non-finite ocular voltage")
    return {
        "posterior_alpha": post[:, :8:2] - post[:, 1:8:2],
        "ocular": np.column_stack([post[:, 8:], eye_mean]),
    }


def measured_features(wave, times):
    def window(start, stop):
        return wave[:, :, (times >= start) & (times < stop)]

    cue = cue_features(window(400, 1200), window(-200, 0)[:, 8:])
    pre = log_alpha(window(-900, -100)[:, :8])
    return dict(posterior_alpha=cue["posterior_alpha"], before_cue=pre[:, ::2] - pre[:, 1::2],
                ocular=cue["ocular"])


def eeg_grid(eeg):
    n = int(eeg["nTrials"])
    arf = eeg["arf"]
    labels = list(arf["chanLabels"])
    times = np.arange(eeg["preTime"], eeg["postTime"] + 1, 4)
    if not np.array_equal(times, np.arange(-1000, 1752, 4)) or eeg["data"].shape != (n, len(labels), len(times)):
        raise ValueError("Unexpected sampling grid or EEG array dimensions")
    if len(labels) != len(set(labels)) or not set(CHANNELS) <= set(labels):
        raise ValueError("Unexpected electrode labels")
    return labels, times


def read_day_two(path):
    mat = loadmat(path, simplify_cells=True, variable_names=["eeg", "beh"])
    eeg, beh = mat["eeg"], mat["beh"]
    labels, times = eeg_grid(eeg)
    n = len(eeg["data"])
    arf = eeg["arf"]
    names = np.array([s.strip().casefold() for s in beh["OrderName"]])
    angles, clicks, errors = (np.asarray(beh[k], dtype=float) for k in ("pChan", "rChan", "ltmErr"))
    artifacts = np.asarray(arf["artIndCleaned"])
    if any(v.shape != (n,) for v in (names, angles, clicks, errors, artifacts)) or not np.isin(artifacts, [0, 1]).all():
        raise ValueError("Trial alignment or artifact mask differs")
    if not (np.isfinite(angles) & (angles >= 0) & (angles <= 360)).all():
        raise ValueError("Invalid studied angle")
    have_click = (clicks >= 0) & (clicks <= 360) & np.isfinite(errors)
    if not np.allclose((clicks[have_click] - angles[have_click] - errors[have_click] + 180) % 360, 180):
        raise ValueError("Signed response error differs from the stored angles")
    first = first_presentations(names)
    if len(first) != 120 or len(set(zip(names, angles % 360))) != 120:
        raise ValueError("Expected 120 fixed object/location pairings within each participant")
    return dict(data=eeg["data"], names=names, angles=angles, clicks=clicks, artifact=artifacts,
                channels=[labels.index(c) for c in CHANNELS], times=times, first=first,
                labels=labels, position_bins=np.asarray(beh["cChan"], dtype=int) - 1)


def read_epochs(path):
    record = read_day_two(path)
    names, angles, clicks, artifacts, times, first = (
        record[k] for k in ("names", "angles", "clicks", "artifact", "times", "first"))
    n = len(names)
    keep = first[(artifacts[first] == 0) & (side(angles[first]) >= 0)]
    wave = record["data"][np.ix_(keep, record["channels"], np.arange(len(times)))]
    trials = dict(names=names[keep], target=side(angles[keep]), reported=side(clicks[keep]),
                source_indices=keep, pairings=dict(zip(names[first], angles[first] % 360)),
                counts=dict(recorded=n, first=len(first), first_artifact=int(artifacts[first].sum()),
                            clean_on_boundary=int(((artifacts[first] == 0) & (side(angles[first]) < 0)).sum()),
                            included=len(keep)))
    return trials, wave, times


def read_person(path):
    trials, wave, times = read_epochs(path)
    trials["features"] = measured_features(wave, times)
    return trials


def item_split(names):
    def key(name):
        return hashlib.sha256(("engram-exo/spatial-v1\n" + name).encode()).hexdigest(), name
    ranked = sorted(set(names), key=key)
    half = len(ranked) // 2
    return ranked[half:], ranked[:half]


def measure(y, preds, ids):
    sub = individual(y, preds, ids)
    valid = [r for r in sub if r["balanced_accuracy"] is not None]
    if not valid:
        raise ValueError("No participants have both target sides")
    return dict(macro_balanced_accuracy=float(np.mean([r["balanced_accuracy"] for r in valid])),
                macro_recall=np.mean([r["recall"] for r in valid], axis=0).tolist(),
                pooled_confusion=np.sum([r["matrix"] for r in sub], axis=0).tolist(), subjects=sub)


def run(cache, fetch=False):
    specs = json.loads(LOCK.read_text())
    people = sorted(map(int, specs))
    if len(people) != 27:
        raise ValueError("Expected the 27 participants in the frozen protocol")
    cache.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        paths = list(pool.map(lambda p: source_file(cache, p, specs[str(p)], fetch), people))
    sessions = [read_person(path) for path in paths]
    catalog = set(sessions[0]["pairings"])
    if any(set(s["pairings"]) != catalog for s in sessions):
        raise ValueError("Stimulus vocabulary differs between participants")
    train_items, held_items = item_split(catalog)
    ids = np.concatenate([np.full(len(s["names"]), p) for p, s in zip(people, sessions)])
    objects, y, clicks = (np.concatenate([s[k] for s in sessions]) for k in ("names", "target", "reported"))
    train = np.isin(ids, people[:18]) & np.isin(objects, train_items)
    test = np.isin(ids, people[18:]) & np.isin(objects, held_items)
    if set(ids[train]) & set(ids[test]) or set(objects[train]) & set(objects[test]):
        raise ValueError("Test identities overlap training")
    strata = dict.fromkeys(held_items, "ring")
    features = {name: np.vstack([s["features"][name] for s in sessions])
                for name in sessions[0]["features"]}
    features["ocular_plus_posterior"] = np.column_stack([features["ocular"], features["posterior_alpha"]])
    pred, scores = {}, {}
    for k, x in features.items():
        pred[k] = predict(x[train], y[train], x[test])
        scores[k] = measure(y[test], pred[k], ids[test])
        scores[k]["crossed_interval"] = crossed_interval(y[test], pred[k], ids[test], objects[test], strata, held_items)
    gain = scores["ocular_plus_posterior"]["macro_balanced_accuracy"] - scores["ocular"]["macro_balanced_accuracy"]
    gain_ci = crossed_interval(y[test], pred["ocular_plus_posterior"], ids[test], objects[test], strata, held_items,
                               baseline_predictions=pred["ocular"])
    true, response, main = y[test], clicks[test], pred["posterior_alpha"]
    valid = response >= 0
    errors = valid & (response != true)
    behavior = dict(valid_responses=int(valid.sum()), correct_side=int((valid & (response == true)).sum()),
                    prediction_agrees_with_click=int((valid & (main == response)).sum()),
                    wrong_side_clicks=int(errors.sum()), prediction_follows_target_on_error=int((errors & (main == true)).sum()),
                    prediction_follows_click_on_error=int((errors & (main == response)).sum()))
    studied_angles = [[s["pairings"][name] for s in sessions] for name in sorted(catalog)]
    studied_sides = side(studied_angles)
    varied = int(((studied_sides == 0).any(axis=1) & (studied_sides == 1).any(axis=1)).sum())
    report = dict(
        dataset="Sutterer et al. 2019, experiment 1, day 2", class_order=CLASSES,
        train_people=people[:18], test_people=people[18:], train_items=train_items, test_items=held_items,
        items_assigned_both_sides_across_people=varied,
        train_counts=np.bincount(y[train], minlength=2).tolist(),
        test_counts=np.bincount(true, minlength=2).tolist(),
        audit={p: s["counts"] for p, s in zip(people, sessions)}, models=scores,
        ocular_plus_posterior_minus_ocular=dict(delta=gain, crossed_paired=gain_ci), behavior=behavior,
    )
    rows = zip(ids[test], objects[test], true, response, *(pred[k] for k in features))
    return report, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fetch", action="store_true", help="fetch missing or damaged pinned MAT files (6.28 GB in total)")
    parser.add_argument("--predictions", type=Path)
    args = parser.parse_args()
    if args.predictions and args.predictions.resolve() == args.output.resolve():
        parser.error("Use different paths for the summary and trial predictions")
    result, rows = run(args.cache, args.fetch)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
    if args.predictions:
        with args.predictions.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["subject", "object", "true_side", "clicked_side", *result["models"]])
            writer.writerows(rows)
