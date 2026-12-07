"""Compare concentric 3- and 9-second recall windows on order-balanced Sherlock scenes."""
import argparse
from collections import defaultdict
import hashlib
import io
from itertools import combinations, groupby
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from engram.cartridge import atomic_write
from tools import film_recall as film
from tools.film_opposite import credits
from tools.wave_archive import program_nor, read_nor

SOURCES = Path(__file__).with_name("sherlock-duration-sources.json")
DOCS = SOURCES.parents[1] / "docs"
QUESTIONS = DOCS / "sherlock-duration-questions.json"
LEDGER = DOCS / "sherlock-duration-banks.json"
PEOPLE = tuple(p for p in range(1, 18) if p != 5)
EVENTS = "sherlock_allsubs_events.mat"


def annotations(cache):
    return loadmat(film.source(cache, EVENTS, SOURCES), simplify_cells=True)["ev"]


def anchors(intervals, numbers):
    """First eligible bout per scene; center the six samples on its fixed two-TR grid."""
    labels = defaultdict(set)
    for (start, stop), scene in zip(intervals, numbers):
        if not 1 <= start <= stop or not 1 <= scene <= 50:
            raise ValueError("Unknown event interval or scene")
        for frame in range(int(start) - 1, int(stop)):
            labels[frame].add(int(scene))
    clean = sorted((i, next(iter(ids))) for i, ids in labels.items() if len(ids) == 1)
    found = {}
    for _, group in groupby(enumerate(clean), lambda z: (z[1][0] - z[0], z[1][1])):
        bout = [row for _, row in group]
        start, scene = bout[0]
        last = bout[-1][0]
        # Zero-based first TR must be even. A smaller start breaks equal midpoint distances.
        candidates = range(start + start % 2, last - 4, 2)
        if candidates and scene not in found:
            best = min(candidates, key=lambda i: abs((2 * i + 5) - (start + last)))
            found[scene] = best // 2
    return found


def enroll(cache):
    ev = annotations(cache)
    records = {}
    for person in PEOPLE:
        rows = ev[f"s{person}"]["events"]
        records[person] = anchors(rows["freerecall"], rows["freerecallnum"])
    candidates = []
    for left, right in combinations(PEOPLE, 2):
        a, b = records[left], records[right]
        for x, y in combinations(sorted(a.keys() & b.keys()), 2):
            if (a[x] - a[y]) * (b[x] - b[y]) < 0:
                candidates.append(dict(scenes=[x, y], speakers=[[left, a[x], a[y]], [right, b[x], b[y]]]))
    # This deterministic allocation never sees brain scores and never reuses a 3-second block.
    used, selected = set(), []
    for q in sorted(candidates, key=lambda q: hashlib.sha256(json.dumps(q, sort_keys=True).encode()).digest()):
        keys = {(p, i) for p, a, b in q["speakers"] for w in (a, b) for i in range(w, w + 3)}
        if len(keys) == 12 and used.isdisjoint(keys):
            used.update(keys)
            selected.append(q)
    return dict(candidate_count=len(candidates), questions=selected)


def bank_name(p):
    return f"s{p:02}.nor"


def seal(cache, directory):
    ev = annotations(cache)
    directory.mkdir(parents=True, exist_ok=True)
    ledger = {}
    for p in PEOPLE:
        def load(task):
            name = f"pmc_nn_sherlock_{task}_s{p}.mat"
            data = loadmat(film.source(cache, name, SOURCES))
            return data["rdata"], data["keptvox"].ravel().astype(bool)
        movie, vm = load("movie")
        recall, vr = load("recall")
        if movie.shape != (481, 1976) or recall.shape[0] != 481:
            raise ValueError("Unexpected source dimensions")
        keep = vm & vr & np.isfinite(movie).all(axis=1) & np.isfinite(recall).all(axis=1)
        if not keep.any():
            raise ValueError("No common valid voxels")
        movie = movie[keep].astype(float)
        recall = recall[keep].astype(float)
        ann = ev[f"s{p}"]
        bounds = np.vstack([ann["fullSL1"].astype(int), ann["fullSL2"].astype(int) + 946])
        if bounds.shape != (50, 2) or not ((1 <= bounds[:, 0]) & (bounds[:, 0] <= bounds[:, 1])
                                            & (bounds[:, 1] <= movie.shape[1])).all():
            raise ValueError("Unexpected viewing intervals")
        templates = np.stack([movie[:, a - 1:b].mean(axis=1) for a, b in bounds])
        n = recall.shape[1] // 2
        blocks = recall[:, :2*n].T.reshape(n, 2, keep.sum()).mean(axis=1)
        duplicate = np.flatnonzero(np.all(recall[:, 1:] == recall[:, :-1], axis=0))
        payload = film.pack(version=np.array(1), person=np.array(p), templates=templates.astype("<f4"),
                            blocks=blocks.astype("<f4"), voxels=np.flatnonzero(keep).astype("<u2"),
                            duplicate_edges=duplicate.astype("<u2"))
        image = program_nor(payload)
        if read_nor(image) != payload:
            raise ValueError("NOR readback mismatch")
        path = directory / bank_name(p)
        atomic_write(path, image)
        ledger[str(p)] = dict(sha256=film.fingerprint(path), blocks=n, voxels=int(keep.sum()),
                              duplicate_edges=len(duplicate), payload_bytes=len(payload))
    return ledger


def estimates(rows, duration):
    directions = {d: [r[duration] for r in rows if r["direction"] == d] for d in ("forward", "reverse")}
    return {k: {"hits": v.count(1.), "ties": v.count(.5), "total": len(v)} for k, v in directions.items()}


def sign_reference(deltas):
    """Enumerate one sign per contributing participant, preserving all their paired judgments."""
    totals = np.array([0.])
    for value in deltas:
        totals = np.concatenate((totals + value, totals - value))
    return int((totals >= sum(deltas)).sum()), len(totals)


def score(directory, ledger_path):
    ledger = json.loads(ledger_path.read_text())
    questions = json.loads(QUESTIONS.read_text())["questions"]
    arrays = {}
    for p in PEOPLE:
        path = directory / bank_name(p)
        if film.fingerprint(path) != ledger[str(p)]["sha256"]:
            raise ValueError(f"Bank differs from commitment: {p}")
        with np.load(io.BytesIO(read_nor(path.read_bytes())), allow_pickle=False) as data:
            if int(data["version"]) != 1 or int(data["person"]) != p:
                raise ValueError("Unknown archive or participant")
            arrays[p] = data["templates"], data["blocks"], set(data["duplicate_edges"].tolist())
    outcomes = []
    rotations = np.zeros((2, 50))
    participants = defaultdict(float)
    used = set()
    for number, q in enumerate(questions, 1):
        x, y = np.array(q["scenes"]) - 1
        ix, iy = (x + np.arange(50)) % 50, (y + np.arange(50)) % 50
        directions = []
        for p, a, b in q["speakers"]:
            templates, blocks, duplicates = arrays[p]
            patterns = []
            for w in (a, b):
                keys = {(p, j) for j in range(w, w + 3)}
                if w < 0 or w + 3 > len(blocks) or not used.isdisjoint(keys):
                    raise ValueError("Invalid or overlapping window")
                if any(edge in duplicates for edge in range(w*2, w*2 + 5)):
                    raise ValueError("Selected window includes duplicated source frames")
                used.update(keys)
                patterns.extend([blocks[w+1], blocks[w:w+3].mean(axis=0, dtype=float)])
            corr = film.correlations(np.stack(patterns), templates)
            row = dict(question=number, person=p, direction="forward" if a < b else "reverse")
            directions.append(row["direction"])
            for i, duration in enumerate(("3s", "9s")):
                margin = (corr[i, ix] - corr[i, iy]) + (corr[i+2, iy] - corr[i+2, ix])
                credit = credits(margin)
                row[duration] = float(credit[0])
                rotations[i] += credit
            participants[p] += row["9s"] - row["3s"]
            outcomes.append(row)
        if sorted(directions) != ["forward", "reverse"]:
            raise ValueError("Order imbalance")
    n = len(outcomes)
    totals = rotations[:, 0]
    delta = float(totals[1] - totals[0])
    extreme, possible = sign_reference(list(participants.values()))
    p_delta = extreme / possible
    by_duration = {}
    for i, d in enumerate(("3s", "9s")):
        directions = estimates(outcomes, d)
        mapping_count = int((rotations[i] >= totals[i]).sum())
        by_duration[d] = dict(credit=float(totals[i]), total=n, accuracy=float(totals[i]/n),
                              directions=directions, rotations_at_least=mapping_count, rotation_p=mapping_count/50)
    coverage = len(questions) >= 20 and len(participants) >= 8
    dirs = by_duration["9s"]["directions"].values()
    recognized = (coverage and all(v["hits"]+.5*v["ties"] > v["total"]/2 for v in dirs)
                  and by_duration["9s"]["rotation_p"] <= .05)
    return dict(groups=len(questions), people=len(participants), assignments=n, chronology_credit=n/2,
                durations=by_duration, difference_credit=delta, difference_fraction=delta/n,
                improved=sum(r["9s"] > r["3s"] for r in outcomes),
                worsened=sum(r["9s"] < r["3s"] for r in outcomes),
                unchanged=sum(r["9s"] == r["3s"] for r in outcomes),
                participant_deltas=dict(sorted(participants.items())), sign_at_least=extreme,
                sign_permutations=possible, one_sided_p=p_delta, duration_gate=bool(coverage and delta>0 and p_delta<=.05),
                nine_second_recognition_gate=bool(recognized), decisions=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb", required=True)
    for verb in ("fetch", "enroll", "seal"):
        sub = verbs.add_parser(verb)
        sub.add_argument("cache", type=Path)
        if verb == "seal":
            sub.add_argument("directory", type=Path)
    sub = verbs.add_parser("score")
    sub.add_argument("directory", type=Path)
    sub.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args()
    if args.verb == "fetch":
        film.fetch(args.cache, SOURCES)
        return
    if args.verb == "enroll":
        result = enroll(args.cache)
    elif args.verb == "seal":
        result = seal(args.cache, args.directory)
    else:
        result = score(args.directory, args.ledger)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
