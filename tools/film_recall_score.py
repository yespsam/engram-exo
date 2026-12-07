"""Unblind committed film-recall similarity scores and evaluate order and speech controls."""
import argparse
import csv
from collections import Counter
import hashlib
import itertools
import json
from pathlib import Path
import re

import numpy as np
from openpyxl import load_workbook

from tools.film_recall import PEOPLE, SOURCES, TR, WIDTH, source

LEDGER = Path(__file__).resolve().parents[1] / "docs" / "film-recall-ledger.json"
METHODS = ("brain", "time", "speech", "time_and_speech")


def integers(value):
    return {int(s) for s in re.findall(r"-?\d+", str(value))}


def labels(cache, person, sources=SOURCES):
    book = load_workbook(source(cache, f"sub-{person}_recall.xlsx", sources), read_only=True, data_only=True)
    sheet = iter(book.worksheets[0].values)
    fields = next(sheet)
    rows = []
    for values in sheet:
        row = dict(zip(fields, values))
        if row["startsec_adj"] is None or row["endsec_adj"] is None:
            continue
        films = {v for v in integers(row["movies"]) if v > 0}
        scenes = {v for v in integers(row["scenes"]) if 0 < v < 1000}
        rows.append((float(row["startsec_adj"]), float(row["endsec_adj"]), films, scenes))
    book.close()
    return rows


def window_labels(rows, start):
    seen_films, seen_scenes = set(), set()
    film_votes, scene_votes = Counter(), Counter()
    for t in start + (np.arange(WIDTH) + .5) * TR:
        films, scenes = set(), set()
        for begin, end, f, s in rows:
            if begin <= t < end:
                films.update(f)
                scenes.update(s)
        seen_films.update(films)
        seen_scenes.update(scenes)
        if len(films) == 1:
            film_votes.update(films)
            if len(scenes) == 1:
                scene_votes.update(scenes)
    def unique(votes, seen):
        if len(seen) == 1:
            key = next(iter(seen))
            if votes[key] >= 4:
                return key
        return 0
    return unique(film_votes, seen_films), unique(scene_votes, seen_scenes)


def speech_features(utterances, start):
    stop = start + WIDTH * TR
    intervals = []
    words = 0.
    for a, b, n in utterances:
        left, right = max(start, a), min(stop, b)
        if right > left:
            intervals.append((left, right))
            words += n * (right - left) / (b - a)
    covered, last = 0., start
    for left, right in sorted(intervals):
        covered += max(0., right - max(left, last))
        last = max(last, right)
    return covered / (stop - start), words / (stop - start)


def recall_rows(cache, person, n_windows, ids, groups, sources=SOURCES):
    annotation = labels(cache, person, sources)
    with source(cache, f"sub-{person}_task-recall_run-01_events.tsv", sources).open() as f:
        utterances = []
        for row in csv.DictReader(f, delimiter="\t"):
            a, dur = float(row["onset"]), float(row["duration"])
            if dur > 0:
                words = len(re.findall(r"\b[\w]+(?:['’][\w]+)*\b", row["recall_transcript"]))
                utterances.append((a, a + dur, words))
    rows, exclusions = [], Counter()
    for i in range(n_windows):
        start = i * TR * WIDTH
        film, scene = window_labels(annotation, start)
        if film not in range(1, 6):
            exclusions["other_film" if film else "ambiguous_or_insufficient"] += 1
            continue
        row = dict(window=i, film=film, nuisance=[(i + .5) / n_windows, *speech_features(utterances, start)])
        if scene in ids[groups == film]:
            row["scene"] = scene
        rows.append(row)
    return rows, dict(exclusions)


def trials(cache, directory, person, expected):
    path = directory / f"{person}-scores.npz"
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected["scores_sha256"]:
        raise ValueError("Scores differ from pre-scoring commitment")
    with np.load(path, allow_pickle=False) as payload:
        scores, scenes = payload["film_scores"], payload["scene_scores"]
        ids, groups = payload["scene_id"], payload["scene_film"]
    if scores.shape != (expected["windows"], 5) or scenes.shape != (len(scores), len(ids)):
        raise ValueError("Incomplete set of window scores")
    rows, exclusions = recall_rows(cache, person, len(scores), ids, groups)
    for row in rows:
        i = row["window"]
        row["brain"] = int(scores[i].argmax() + 1)
        if "scene" in row:
            other = np.flatnonzero(groups == row["film"])
            row.update(within=int(ids[other[scenes[i, other].argmax()]]),
                       global_scene=int(ids[scenes[i].argmax()]), candidates=len(other))
    return rows, exclusions


def neighbors(train_x, train_y, test_x):
    scale = train_x.std(axis=0)
    scale[scale < 1e-8] = 1
    distances = np.sum(((test_x[:, None, :] - train_x[None, :, :]) / scale)**2, axis=2)
    nearest = np.argsort(distances, axis=1, kind="stable")[:, :9]
    return [int(np.bincount(train_y[n], minlength=6)[1:].argmax() + 1) for n in nearest]


def equal_film(confusion):
    totals = confusion.sum(axis=1)
    represented = totals > 0
    if not represented.any():
        raise ValueError("No eligible recall windows")
    return float((confusion.diagonal()[represented] / totals[represented]).mean())


def score(cache, directory, ledger):
    rows, exclusions = {}, {}
    for p in PEOPLE:
        rows[p], exclusions[p] = trials(cache, directory, p, ledger[p])
    subjects, matrices = {}, []
    for p, held in rows.items():
        train = [r for q in PEOPLE if q != p for r in rows[q]]
        x = np.array([r["nuisance"] for r in train])
        y = np.array([r["film"] for r in train])
        test = np.array([r["nuisance"] for r in held])
        for m, cols in (("time", [0]), ("speech", [1, 2]), ("time_and_speech", [0, 1, 2])):
            for row, pred in zip(held, neighbors(x[:, cols], y, test[:, cols])):
                row[m] = pred
        estimates = {}
        for method in METHODS:
            table = np.zeros((5, 5), dtype=int)
            for r in held:
                table[r["film"] - 1, r[method] - 1] += 1
            estimates[method] = dict(hits=int(table.trace()), film_balanced=equal_film(table))
            if method == "brain":
                matrices.append(table)
                estimates[method]["rows_truth_columns_prediction"] = table.tolist()
        specific = [r for r in held if "scene" in r]
        subjects[p] = dict(windows=ledger[p]["windows"], eligible=len(held), exclusions=exclusions[p],
                           films_represented=len({r["film"] for r in held}), methods=estimates,
                           scene=dict(eligible=len(specific), distinct_events=len({r["scene"] for r in specific}),
                                     within_hits=sum(r["scene"] == r["within"] for r in specific),
                                     all_hits=sum(r["scene"] == r["global_scene"] for r in specific),
                                     within_chance_hits=sum(1 / r["candidates"] for r in specific)))
    macro = {m: float(np.mean([s["methods"][m]["film_balanced"] for s in subjects.values()])) for m in METHODS}
    permutation = [np.mean([equal_film(mat[:, order]) for mat in matrices])
                   for order in itertools.permutations(range(5))]
    tail = int(sum(v >= macro["brain"] - 1e-12 for v in permutation))
    passed = (all(s["films_represented"] == 5 for s in subjects.values())
              and sum(s["methods"]["brain"]["film_balanced"] > .2 for s in subjects.values()) >= 3
              and all(macro["brain"] > macro[m] for m in METHODS[1:]) and tail / 120 <= .05)
    return dict(subjects=subjects, person_and_film_balanced=macro,
                at_least_observed_mappings=tail, total_mappings=120, permutation_p=tail / 120,
                five_film_criterion_met=bool(passed))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("archive_directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(score(args.cache, args.archive_directory, json.loads(LEDGER.read_text())),
                     ensure_ascii=False, indent=2, allow_nan=False))
