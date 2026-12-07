"""Can sealed brain patterns distinguish two memories recalled at nearly the same progress?"""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations, permutations
import json
from pathlib import Path

import numpy as np

from tools import film_recall as film
from tools.film_recall_score import LEDGER as EARLIER_LEDGER, recall_rows


PEOPLE = ("11", "12", "13", "14", "17", "19", "20")
SOURCES = Path(__file__).with_name("film-progress-sources.json")
LEDGER = EARLIER_LEDGER.with_name("film-progress-ledger.json")
METHODS = ("brain", "time", "speech", "time_and_speech")
TOL = 1e-12


def matched_pairs(records, kind, lengths):
    """Only timing and the two content labels can affect question selection."""
    eligible = {p: [r for r in rows if kind in r] for p, rows in records.items()}
    points = {(p, r["window"]): Fraction(2 * r["window"] + 1, 2 * lengths[p])
              for p, rows in eligible.items() for r in rows}
    candidates = []
    for a, b in combinations(sorted(eligible), 2):
        for left in eligible[a]:
            for right in eligible[b]:
                if left[kind] == right[kind] or (kind == "scene" and left["film"] != right["film"]):
                    continue
                i, j = left["window"], right["window"]
                gap = abs(points[a, i] - points[b, j])
                if gap <= Fraction(1, 50):
                    candidates.append((gap, a, b, i, j, left[kind], right[kind]))
    used, used_targets, pairs = set(), set(), []
    for gap, a, b, i, j, x, y in sorted(candidates):
        key = (a, b, min(x, y), max(x, y))
        if (a, i) in used or (b, j) in used or key in used_targets:
            continue
        used.update([(a, i), (b, j)])
        used_targets.add(key)
        pairs.append((a, b, i, j, x, y, float(gap)))
    audit = dict(eligible_windows=sum(map(len, eligible.values())), before_deduplication=len(candidates),
                 unused_eligible_windows=sum(map(len, eligible.values())) - 2 * len(pairs))
    return pairs, audit


def nuisance_scores(calibration, target, kind, ids, columns):
    train = [row for rows in calibration.values() for row in rows if kind in row]
    x = np.array([r["nuisance"] for r in train])[:, columns]
    y = np.array([r[kind] for r in train])
    scale = x.std(axis=0)
    x = x / np.where(scale > 1e-8, scale, 1.)
    prior = x.mean(axis=0)
    centers = np.array([(x[y == k].sum(axis=0) + 3 * prior) / ((y == k).sum() + 3) for k in ids])
    out = {}
    for p, rows in target.items():
        for row in rows:
            features = np.asarray(row["nuisance"])[columns] / np.where(scale > 1e-8, scale, 1.)
            out[p, row["window"]] = -np.sum((centers - features)**2, axis=1)
    return out


def credits(margin):
    return (margin > TOL).astype(float) + .5 * (np.abs(margin) <= TOL)


def margins(left, right, x, y):
    row = np.arange(len(left))
    return left[row, x] - left[row, y], right[row, y] - right[row, x]


def reference(left, right, x, y, weights, groups, kind, observed):
    size = left.shape[1]
    if kind == "film":
        maps = np.array(list(permutations(range(size))))
    else:
        rng = np.random.default_rng(20261207)
        maps = np.empty((9999, size), dtype=int)
        for group in np.unique(groups):
            cols = np.flatnonzero(groups == group)
            shifts = rng.integers(len(cols), size=len(maps))
            maps[:, cols] = cols[(np.arange(len(cols))[None, :] + shifts[:, None]) % len(cols)]
    tail = 0
    for k in range(0, len(maps), 128):
        mapping = maps[k:k + 128]
        a, b = margins(left, right, mapping[:, x], mapping[:, y])
        tail += int(np.sum(np.sum(credits(a + b) * weights, axis=1) >= observed - TOL))
    add = int(kind == "scene")
    return dict(mappings=len(maps), at_least_observed=tail, p=(tail + add) / (len(maps) + add))


def evaluate_task(records, calibration, brain, ids, groups, kind, lengths):
    pairs, audit = matched_pairs(records, kind, lengths)
    result = dict(selection=audit, pairs=len(pairs))
    if not pairs:
        return dict(result, meets_primary_criterion=False) if kind == "scene" else result
    dyads = [(a, b) for a, b, *_ in pairs]
    counts = Counter(dyads)
    weights = np.array([1 / (len(counts) * counts[d]) for d in dyads])
    col = {int(k): i for i, k in enumerate(ids)}
    x = np.array([col[q[4]] for q in pairs])
    y = np.array([col[q[5]] for q in pairs])
    participants = sorted({p for dyad in counts for p in dyad})
    result.update(people=participants, dyads=len(counts), distinct_targets=len(set(x) | set(y)),
                  median_gap_pp=float(np.median([q[-1] for q in pairs]) * 100),
                  max_gap_pp=max(q[-1] for q in pairs) * 100, methods={}, by_dyad={})
    for method, columns in zip(METHODS, (None, [0], [1, 2], [0, 1, 2])):
        scores = brain if method == "brain" else nuisance_scores(calibration, records, kind, ids, columns)
        left = np.array([scores[a, i] for a, _, i, *_ in pairs])
        right = np.array([scores[b, j] for _, b, _, j, *_ in pairs])
        m1, m2 = margins(left, right, x, y)
        credit = credits(m1 + m2)
        observed = float(np.sum(credit * weights))
        result["methods"][method] = dict(hits=int(np.sum(credit == 1)), ties=int(np.sum(credit == .5)),
                                        dyad_balanced=observed, both_individually_correct=int(np.sum((m1 > TOL) & (m2 > TOL))))
        for d, n in sorted(counts.items()):
            sel = np.array([pair == d for pair in dyads])
            item = result["by_dyad"].setdefault("/".join(d), dict(n=n))
            item[method] = float(np.mean(credit[sel]))
        if method == "brain":
            result["mapping_reference"] = reference(left, right, x, y, weights, groups, kind, observed)
    result["omit_one_person"] = {}
    for p in participants:
        remaining = [v["brain"] for d, v in result["by_dyad"].items() if p not in d.split("/")]
        result["omit_one_person"][p] = float(np.mean(remaining)) if remaining else None
    if kind == "scene":
        observed = result["methods"]["brain"]["dyad_balanced"]
        result["meets_primary_criterion"] = bool(len(pairs) >= 20 and len(participants) >= 5 and len(counts) >= 5
                and observed > .5 and all(observed > result["methods"][m]["dyad_balanced"] for m in METHODS[1:])
                and result["mapping_reference"]["p"] <= .05)
    return result


def local_order(records):
    progress = {}
    for person, rows in records.items():
        by_film = defaultdict(list)
        for row in rows:
            by_film[row["film"]].append(row["window"])
        for windows in by_film.values():
            for rank, window in enumerate(sorted(windows)):
                progress[person, window] = Fraction(2 * rank + 1, 2 * len(windows))
    return progress


def chronology_check(records, lengths, ids, brain):
    pairs, _ = matched_pairs(records, "scene", lengths)
    progress = local_order(records)
    cols = {int(key): i for i, key in enumerate(ids)}
    dyads = defaultdict(list)
    cross = {k: Counter(pairs=0, brain_hits=0, brain_ties=0) for k in ("correct", "tied", "wrong")}
    for a, b, i, j, x, y, _ in pairs:
        direction = (progress[a, i] - progress[b, j]) * (cols[x] - cols[y])
        category = "correct" if direction > 0 else "wrong" if direction < 0 else "tied"
        dyads[a, b].append({"correct": 1., "tied": .5, "wrong": 0.}[category])
        left, right = brain[a, i], brain[b, j]
        margin = (left[cols[x]] - left[cols[y]]) + (right[cols[y]] - right[cols[x]])
        cross[category].update(pairs=1, brain_hits=int(margin > TOL), brain_ties=int(abs(margin) <= TOL))
    return dict(pairs=len(pairs), order_hits=cross["correct"]["pairs"], order_ties=cross["tied"]["pairs"],
                dyad_balanced=float(np.mean([np.mean(v) for v in dyads.values()])) if pairs else None,
                brain_by_order_outcome={k: dict(t) for k, t in cross.items()})


def score(cache, directory, *, chronology=False):
    ledger = json.loads(LEDGER.read_bytes())
    records, calibration, audit, brain = {}, {}, {}, {"film": {}, "scene": {}}
    ids, groups = None, None
    lengths = {p: ledger[p]["windows"] for p in PEOPLE}
    for p in PEOPLE:
        path = directory / f"{p}-scores.npz"
        if film.fingerprint(path) != ledger[p]["scores_sha256"]:
            raise ValueError(f"{p} differs from sealed scores")
        with np.load(path, allow_pickle=False) as d:
            if ids is None:
                ids, groups = d["scene_id"], d["scene_film"]
            if not np.array_equal(ids, d["scene_id"]) or not np.array_equal(groups, d["scene_film"]):
                raise ValueError("Unequal scene catalogs")
            for kind, cols in (("film", 5), ("scene", len(ids))):
                data = d[kind + "_scores"]
                if data.shape != (lengths[p], cols) or not np.isfinite(data).all():
                    raise ValueError("Invalid score matrix")
                brain[kind].update({(p, i): s for i, s in enumerate(data)})
        records[p], excluded = recall_rows(cache, p, lengths[p], ids, groups, sources=SOURCES)
        audit[p] = dict(windows=lengths[p], film_windows=len(records[p]),
                        scene_windows=sum("scene" in r for r in records[p]), exclusions=excluded)
    if chronology:
        return chronology_check(records, lengths, ids, brain["scene"])
    old = json.loads(EARLIER_LEDGER.read_text())
    for p in film.PEOPLE:
        calibration[p], _ = recall_rows(cache, p, old[p]["windows"], ids, groups, sources=SOURCES)
    return dict(test_subjects=audit, calibration_people=list(film.PEOPLE),
                scene=evaluate_task(records, calibration, brain["scene"], ids, groups, "scene", lengths),
                film=evaluate_task(records, calibration, brain["film"], np.arange(1, 6), None, "film", lengths))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="action", required=True)
    verbs.add_parser("fetch").add_argument("cache", type=Path)
    s = verbs.add_parser("seal")
    s.add_argument("person", choices=PEOPLE)
    s.add_argument("cache", type=Path)
    s.add_argument("bank", type=Path)
    for name in ("score", "chronology"):
        e = verbs.add_parser(name)
        e.add_argument("cache", type=Path)
        e.add_argument("directory", type=Path)
    args = parser.parse_args()
    if args.action == "fetch":
        film.fetch(args.cache, SOURCES)
    elif args.action == "seal":
        print(json.dumps(film.seal(args.cache, args.bank, args.person, SOURCES)))
    else:
        print(json.dumps(score(args.cache, args.directory, chronology=args.action == "chronology"), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
