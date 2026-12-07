"""Rank all 50 Sherlock viewing templates for every fixed three-second recall block."""
import argparse
import hashlib
import io
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from tools import film_recall as film
from tools import sherlock_duration as study
from tools.wave_archive import read_nor

SUPPORT = study.DOCS / "sherlock-search-support.json"
COMMITMENT = study.DOCS / "sherlock-search-predictions.json"
SCENES = np.arange(1, 51)
SIGMA = .05


def label_blocks(intervals, scenes, length):
    """One-based inclusive sample boundaries; both samples must have the same single label."""
    codes = np.zeros(2 * length, dtype=np.int16)
    for (a, b), scene in zip(intervals, scenes):
        if not 1 <= a <= b or not 1 <= scene <= len(SCENES):
            raise ValueError("Invalid source annotation")
        scene = int(scene)
        region = codes[int(a)-1:int(b)]
        region[:] = np.where((region == 0) | (region == scene), scene, -1)
    left, right = codes[::2], codes[1::2]
    return np.where((left > 0) & (left == right), left, 0).astype(np.uint8)


def enrollment(cache):
    events = study.annotations(cache)
    ledger = json.loads(study.LEDGER.read_text())
    old = json.loads(study.QUESTIONS.read_text())["questions"]
    held = sorted(set(SCENES.tolist()) - {s for q in old for s in q["scenes"]})
    seen = set()
    truth, people = {}, {}
    for p in study.PEOPLE:
        rows = events[f"s{p}"]["events"]
        n = ledger[str(p)]["blocks"]
        labels = label_blocks(rows["freerecall"], rows["freerecallnum"], n)
        selected = np.where(np.isin(labels, held), labels, 0).astype("u1")
        ids = np.unique(selected[selected > 0]).tolist()
        seen.update(ids)
        people[str(p)] = dict(blocks=n, scored=int(np.count_nonzero(selected)), scenes=len(ids),
                              selected_labels_sha256=hashlib.sha256(selected.tobytes()).hexdigest())
        truth[p] = labels
    summary = dict(held_scenes=held, represented=sorted(seen), people=people,
                   scored=sum(v["scored"] for v in people.values()))
    return truth, summary


def ranking(scores):
    if scores.ndim != 2 or scores.shape[1] != 50 or not np.isfinite(scores).all():
        raise ValueError("Invalid template scores")
    return (np.argsort(-scores, axis=1, kind="stable") + 1).astype("u1")


def predict(directory, output):
    """No recall annotation, old questions, or scan-progress model enters this path."""
    ledger = json.loads(study.LEDGER.read_text())
    payload = {}
    for p in study.PEOPLE:
        bank = directory / study.bank_name(p)
        if film.fingerprint(bank) != ledger[str(p)]["sha256"]:
            raise ValueError(f"Bank fingerprint mismatch: {p}")
        with np.load(io.BytesIO(read_nor(bank.read_bytes())), allow_pickle=False) as z:
            if int(z["version"]) != 1 or int(z["person"]) != p:
                raise ValueError("Wrong archive or participant")
            ranks = ranking(film.correlations(z["blocks"], z["templates"]))
        if len(ranks) != ledger[str(p)]["blocks"]:
            raise ValueError("Bank length differs from the ledger")
        payload[f"s{p:02}"] = ranks
    atomic_write(output, film.pack(**payload))
    return dict(sha256=film.fingerprint(output), blocks=sum(len(v) for v in payload.values()), candidates=50)


def progress(length):
    return (np.arange(length) + .5) / length


def timing_ranking(truth, person):
    """LOPO scene frequencies around this relative time, giving each training speaker equal weight."""
    targets = progress(len(truth[person]))
    scores = np.zeros((len(targets), len(SCENES)))
    for other, labels in truth.items():
        if other == person:
            continue
        usable = labels > 0
        distance = (targets[:, None] - progress(len(labels))[usable]) / SIGMA
        weights = np.exp(-.5 * distance**2)
        weights /= weights.sum(axis=1, keepdims=True)
        scores += film.finite_product(weights, (labels[usable, None] == SCENES).astype(float))
    return ranking(scores)


def hit_summary(ranks, labels, mask):
    """Average blocks within each true scene before averaging this speaker's scenes."""
    y = labels[mask]
    top = ranks[mask]
    correct = top == y[:, None]
    rows = np.unique(y)
    if not len(rows):
        raise ValueError("No eligible scene for participant")
    result = {}
    for k in (1, 5):
        hits = correct[:, :k].any(axis=1)
        result[f"top{k}"] = dict(hits=int(hits.sum()), total=len(y),
                                 balanced=float(np.mean([hits[y == s].mean() for s in rows])))
    # Equal weighting per scene, using the same denominator under every circular rotation.
    counts = np.bincount(y, minlength=51)
    weights = 1. / (counts[y] * len(rows))
    shift = (top[:, 0].astype(int) - y.astype(int)) % 50
    rotated = np.bincount(shift, weights=weights, minlength=50)
    return result, rotated


def paired_reference(diffs):
    observed = sum(diffs)
    perm = np.array([0.])
    for d in diffs:
        perm = np.concatenate((perm + d, perm - d))
    return int((perm >= observed - 1e-12).sum()), len(perm)


def inputs(cache, predictions):
    locked = json.loads(COMMITMENT.read_text())
    if film.fingerprint(predictions) != locked["sha256"]:
        raise ValueError("Rankings differ from the label-blind commitment")
    truth, support = enrollment(cache)
    if support != json.loads(SUPPORT.read_text()):
        raise ValueError("Evaluation windows differ from the frozen set")
    with np.load(predictions, allow_pickle=False) as data:
        for p, y in truth.items():
            guesses = data[f"s{p:02}"]
            if guesses.shape != (len(y), 50) or not np.all(np.sort(guesses, axis=1) == SCENES):
                raise ValueError("Incomplete scene ranking")
            yield p, y, np.isin(y, support["held_scenes"]), guesses, timing_ranking(truth, p)


def rerank(cache, predictions):
    counts = dict(corrected=0, spoiled=0, changed=0, hits=0, windows=0)
    brain_time = []
    time_only = []
    for _, y, mask, brain, time in inputs(cache, predictions):
        shortlist = time[mask, :5]
        positions = np.argsort(brain[mask], axis=1)
        rank_in_brain = np.take_along_axis(positions, shortlist.astype(int) - 1, axis=1)
        first = shortlist[np.arange(len(shortlist)), rank_in_brain.argmin(axis=1)]
        truth = y[mask]
        before = shortlist[:, 0] == truth
        after = first == truth
        counts["corrected"] += int((~before & after).sum())
        counts["spoiled"] += int((before & ~after).sum())
        counts["changed"] += int((first != shortlist[:, 0]).sum())
        counts["hits"] += int(after.sum())
        counts["windows"] += len(truth)
        for values, accuracies in ((before, time_only), (after, brain_time)):
            accuracies.append(np.mean([values[truth == s].mean() for s in np.unique(truth)]))
    exceed, n = paired_reference(np.subtract(brain_time, time_only))
    return dict(**counts, balanced=float(np.mean(brain_time)), timing_balanced=float(np.mean(time_only)),
                sign_at_least=exceed, sign_total=n)


def score(cache, predictions):
    people = {}
    all_rotations = []
    represented = set()
    for p, y, take, guesses, time_ranks in inputs(cache, predictions):
        brain, shifts = hit_summary(guesses, y, take)
        time, _ = hit_summary(time_ranks, y, take)
        people[str(p)] = dict(brain=brain, time=time)
        all_rotations.append(shifts)
        represented.update(np.unique(y[take]).tolist())
    totals = {}
    for method in ("brain", "time"):
        totals[method] = {}
        for key in ("top1", "top5"):
            across = [v[method][key] for v in people.values()]
            totals[method][key] = dict(hits=sum(v["hits"] for v in across), total=sum(v["total"] for v in across),
                                       balanced=float(np.mean([v["balanced"] for v in across])))
    rotated = np.mean(all_rotations, axis=0)
    mapping_count = int((rotated >= rotated[0] - 1e-12).sum())
    diffs = [v["brain"]["top1"]["balanced"] - v["time"]["top1"]["balanced"] for v in people.values()]
    exceed, n = paired_reference(diffs)
    passed = (len(people) >= 8 and len(represented) >= 15 and rotated[0] > .02
              and mapping_count/50 <= .05 and np.mean(diffs) > 0 and exceed/n <= .05)
    return dict(results=totals, participants=people, mapping_at_least=mapping_count, mapping_total=50,
                timing_difference_at_least=exceed, timing_sign_total=n, passed=bool(passed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb", required=True)
    for verb in ("enroll", "predict", "score", "rerank"):
        sub = verbs.add_parser(verb)
        sub.add_argument("directory", type=Path)
        if verb != "enroll":
            sub.add_argument("predictions", type=Path)
    args = parser.parse_args()
    if args.verb == "predict":
        result = predict(args.directory, args.predictions)
    elif args.verb == "enroll":
        _, result = enrollment(args.directory)
    elif args.verb == "rerank":
        result = rerank(args.directory, args.predictions)
    else:
        result = score(args.directory, args.predictions)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
