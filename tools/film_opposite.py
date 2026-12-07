"""Build an order-balanced scene test from annotations, then read independent NOR banks."""
import argparse
from collections import defaultdict
from itertools import combinations
import hashlib
import io
import json
import math
from pathlib import Path

import numpy as np
from openpyxl import load_workbook
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csc_matrix

from tools import film_recall as film
from tools.film_recall_score import integers
from tools.wave_archive import read_nor

LABELS = Path(__file__).with_name("film-opposite-labels.json")
SCANS = LABELS.with_name("film-opposite-scans.json")
DOCS = LABELS.parents[1] / "docs"
QUESTIONS = DOCS / "film-opposite-questions.json"
LEDGER = DOCS / "film-opposite-banks.json"
NEW = {"08", "10", "16", "18"}
WIDTH = 2
SEED = 20261207


def eligible_windows(path, templates):
    """Identify complete single-scene windows on the scanner clock."""
    workbook = load_workbook(path, read_only=True, data_only=True)
    cells = defaultdict(lambda: (set(), set()))
    try:
        rows = iter(workbook.active.values)
        fields = next(rows)
        for values in rows:
            row = dict(zip(fields, values))
            start, end = row["startsec_adj"], row["endsec_adj"]
            if start is None or end is None:
                continue
            first = max(0, math.ceil(start / film.TR - .5))
            stop = math.ceil(end / film.TR - .5)
            for index in range(first, stop):
                films, scenes = cells[index]
                films.update(integers(row["movies"]))
                scenes.update(integers(row["scenes"]))
    finally:
        workbook.close()
    selected = {}
    for i in sorted(k for k in cells if k % WIDTH == 0):
        left, right = cells[i], cells.get(i + 1)
        if left != right or len(left[0]) != 1 or len(left[1]) != 1:
            continue
        g, s = next(iter(left[0])), next(iter(left[1]))
        if templates.get(s) == g:
            selected[i // WIDTH] = s
    return selected


def representatives(path, templates):
    first = {}
    for index, scene in eligible_windows(path, templates).items():
        first.setdefault(scene, index)
    return first


def disjoint(candidates):
    """Maximum number of quadruples. Small hash weights resolve competing allocations."""
    windows = sorted({(p, r, w) for q in candidates for p, r, a, b in q["speakers"] for w in (a, b)})
    if not candidates:
        return []
    index = {window: i for i, window in enumerate(windows)}
    rows, columns, weights = [], [], []
    for col, question in enumerate(candidates):
        key = json.dumps(question, sort_keys=True)
        fraction = int.from_bytes(hashlib.sha256(key.encode()).digest()[:4], "big") / 2**32
        weights.append(1 + fraction / (2 * len(candidates)))
        for p, r, a, b in question["speakers"]:
            for w in (a, b):
                rows.append(index[p, r, w])
                columns.append(col)
    incidence = csc_matrix((np.ones(len(rows)), (rows, columns)), shape=(len(windows), len(candidates)))
    solution = milp(-np.array(weights), integrality=np.ones(len(weights)), bounds=Bounds(0, 1),
                    constraints=LinearConstraint(incidence, 0, 1), options={"mip_rel_gap": 0})
    if not solution.success:
        raise ValueError(f"Question selection failed: {solution.message}")
    return [q for q, chosen in zip(candidates, solution.x) if chosen > .5]


def enroll(cache):
    scenes = [scene for run in (1, 2) for scene in film.movie_segments(cache, run, LABELS)[1]]
    templates = {s: g for s, g, _, _ in scenes}
    records = {}
    for name in sorted(json.loads(LABELS.read_text())):
        if not name.startswith("sub-"):
            continue
        p = name[4:6]
        run = int(name[-6]) if p in NEW else 1
        eligible = {s: g for s, g in templates.items() if g >= 6 or p in NEW}
        records[p, run] = representatives(film.source(cache, name, LABELS), eligible)
    candidates = []
    for left, right in combinations(records, 2):
        if left[0] == right[0]:
            continue
        a, b = records[left], records[right]
        for x, y in combinations(sorted(a.keys() & b.keys()), 2):
            if templates[x] != templates[y] or (a[x] - a[y]) * (b[x] - b[y]) >= 0:
                continue
            candidates.append(dict(film=templates[x], scenes=[x, y],
                                   speakers=[[*left, a[x], a[y]], [*right, b[x], b[y]]]))
    return dict(candidate_count=len(candidates), questions=disjoint(candidates))


def bank_name(person, movie, recall):
    return f"{person}-m{movie}-r{recall}"


def required_banks(questions):
    return sorted({(p, 1 if q["film"] <= 5 else 2, r)
                   for q in questions for p, r, _, _ in q["speakers"]})


def credits(margin):
    margin = np.asarray(margin)
    return (margin > 1e-12).astype(float) + .5 * (np.abs(margin) <= 1e-12)


def evaluate(directory, ledger_path=LEDGER):
    questions = json.loads(QUESTIONS.read_text())["questions"]
    ledger = json.loads(ledger_path.read_text())
    tables, catalogs = {}, {}
    for p, m, r in required_banks(questions):
        name = bank_name(p, m, r)
        path = directory / (name + ".nor")
        if film.fingerprint(path) != ledger[name]["sha256"]:
            raise ValueError(f"Bank differs from commitment: {name}")
        with np.load(io.BytesIO(read_nor(path.read_bytes())), allow_pickle=False) as data:
            if int(data["version"]) != 1:
                raise ValueError(f"Unsupported archive: {name}")
            ids, groups = data["scene_id"], data["scene_film"]
            scores = film.correlations(data["windows"], data["scenes"])
        for g in np.unique(groups):
            mask = groups == g
            catalog = ids[mask].tolist()
            if catalogs.setdefault(int(g), catalog) != catalog:
                raise ValueError("Scene template IDs differ across people")
            tables[p, r, int(g)] = scores[:, mask]

    rng = np.random.default_rng(SEED)
    shifts = {g: rng.integers(len(catalogs[g]), size=9999) for g in sorted({q["film"] for q in questions})}
    reference_sum = np.zeros(9999)
    results, by_film = [], defaultdict(list)
    by_direction = defaultdict(list)
    people = set()
    for q in questions:
        g = q["film"]
        catalog = catalogs[g]
        x, y = [catalog.index(s) for s in q["scenes"]]
        # Held constant for both speakers, all questions and all banks from a film.
        shifted_x, shifted_y = (x + shifts[g]) % len(catalog), (y + shifts[g]) % len(catalog)
        group = {}
        all_single = True
        for p, r, wx, wy in q["speakers"]:
            people.add(p)
            sx, sy = tables[p, r, g][[wx, wy]]
            d1, d2 = sx[x] - sx[y], sy[y] - sy[x]
            hit = float(credits(d1 + d2))
            direction = "forward" if wx < wy else "reverse"
            group[direction] = hit
            by_direction[direction].append(hit)
            by_film[g].append(hit)
            all_single &= bool(min(d1, d2) > 1e-12)
            reference_sum += credits((sx[shifted_x] - sx[shifted_y]) + (sy[shifted_y] - sy[shifted_x]))
        if set(group) != {"forward", "reverse"}:
            raise ValueError("Unbalanced scene question")
        results.append(dict(**group, all_four_single=all_single))

    n = len(questions)
    total = sum(sum(v) for v in by_direction.values())
    exceed = int((reference_sum >= total).sum())
    directions = {k: dict(correct=v.count(1.), ties=v.count(.5), total=len(v)) for k, v in by_direction.items()}
    films = {g: dict(credit=sum(v), total=len(v)) for g, v in by_film.items()}
    omitted = {}
    for person in sorted(people):
        keep = [r for q, r in zip(questions, results) if all(s[0] != person for s in q["speakers"])]
        omitted[person] = sum(r["forward"] + r["reverse"] for r in keep) / (2 * len(keep)) if keep else None
    passed = (n >= 20 and len(people) >= 5 and len(films) >= 3
              and all(sum(v) > len(v) / 2 for v in by_direction.values()) and (exceed + 1) / 10000 <= .05)
    return dict(groups=n, participants=len(people), assignments=2*n, credit=total, accuracy=total/(2*n),
                chronological_credit=n, directions=directions, by_film=films, pass_gate=bool(passed),
                both_speakers_correct=sum(r["forward"] == r["reverse"] == 1. for r in results),
                four_windows_independently_correct=sum(r["all_four_single"] for r in results),
                neither_speaker_correct=sum(r["forward"] == r["reverse"] == 0. for r in results),
                reference_exceedances=exceed, reference_draws=9999, reference_p=(exceed + 1)/10000,
                omit_one_participant=omitted, question_results=results)


def duration_check(cache, directory):
    """Apply the post-result nine-second rule to the original, frozen anchors."""
    questions = json.loads(QUESTIONS.read_text())["questions"]
    ledger = json.loads(LEDGER.read_text())
    eligible, banks, counts = {}, {}, {"windows": 0, "speakers": 0, "groups": 0}
    details = []
    for index, q in enumerate(questions):
        g = q["film"]
        m = 1 if g <= 5 else 2
        x, y = q["scenes"]
        speakers = []
        for p, r, wx, wy in q["speakers"]:
            name = bank_name(p, m, r)
            if name not in banks:
                path = directory / (name + ".nor")
                if film.fingerprint(path) != ledger[name]["sha256"]:
                    raise ValueError(f"Bank differs from commitment: {name}")
                with np.load(io.BytesIO(read_nor(path.read_bytes())), allow_pickle=False) as data:
                    banks[name] = (data["windows"], data["scenes"], data["scene_id"].tolist())
                    template_films = dict(zip(data["scene_id"].tolist(), data["scene_film"].tolist()))
                book = f"sub-{p}_recall{r if p in NEW else ''}.xlsx"
                eligible[name] = eligible_windows(film.source(cache, book, LABELS), template_films)
            windows, templates, ids = banks[name]
            support = [w + 2 < len(windows) and all(eligible[name].get(i) == s for i in range(w, w + 3))
                       for w, s in ((wx, x), (wy, y))]
            counts["windows"] += sum(support)
            counts["speakers"] += int(all(support))
            if all(support):
                speakers.append((windows, templates[[ids.index(x), ids.index(y)]], wx, wy))
        if len(speakers) == 2:
            counts["groups"] += 1
            row = {"question": index + 1}
            for length in (1, 3):
                outcomes = {}
                for windows, templates, wx, wy in speakers:
                    means = [windows[w:w + length].mean(axis=0, dtype=float) for w in (wx, wy)]
                    corr = film.correlations(np.stack(means), templates)
                    margin = corr[0, 0] - corr[0, 1] + corr[1, 1] - corr[1, 0]
                    outcomes["forward" if wx < wy else "reverse"] = float(credits(margin))
                row[f"{length * 3}s"] = outcomes
            details.append(row)
    return {"extendable": counts, "complete_group_results": details,
            "original": {"windows": 4 * len(questions), "speakers": 2 * len(questions), "groups": len(questions)}}


def show(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="action", required=True)
    for verb in ("fetch-labels", "fetch-scans", "enroll", "seal"):
        sub = verbs.add_parser(verb)
        sub.add_argument("cache", type=Path)
        if verb == "seal":
            sub.add_argument("directory", type=Path)
    duration = verbs.add_parser("duration")
    duration.add_argument("cache", type=Path)
    duration.add_argument("directory", type=Path)
    score = verbs.add_parser("score")
    score.add_argument("directory", type=Path)
    score.add_argument("--ledger", type=Path, default=LEDGER,
                       help="Bank fingerprints. Defaults to the published pre-scoring commitment.")
    args = parser.parse_args()
    if args.action in ("fetch-labels", "fetch-scans"):
        film.fetch(args.cache, LABELS if args.action == "fetch-labels" else SCANS)
    elif args.action == "enroll":
        show(enroll(args.cache))
    elif args.action == "seal":
        questions = json.loads(QUESTIONS.read_text())["questions"]
        args.directory.mkdir(exist_ok=True, parents=True)
        audits = {}
        for p, m, r in required_banks(questions):
            name = bank_name(p, m, r)
            path = args.directory / (name + ".nor")
            audits[name] = film.seal(args.cache, path, p, SCANS, movie_run=m, recall_run=r,
                                     width=WIDTH, annotations=LABELS)
            audits[name]["sha256"] = film.fingerprint(path)
        show(audits)
    elif args.action == "duration":
        show(duration_check(args.cache, args.directory))
    else:
        show(evaluate(args.directory, args.ledger))


if __name__ == "__main__":
    main()
