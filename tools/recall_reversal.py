"""Can two readings distinguish opposite reports of the same object's fixed location?"""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from tools.continuity_fork import start_reader
from tools.game_save import encode
from tools.memory_transfer import dump
from tools.recall_bit import MODELS, digest, load_model
from tools.recognition import ridge_scores
from tools.recognition_objects import crossed_weights
from tools.spatial_recall import LOCK, cue_features, read_day_two, side, source_file
from tools.spatial_storage import posterior
from tools.spatial_transfer import SOURCE_RESULT, TARGET_LOCK, paired_window, read_target
from tools.wave_archive import program_nor, read_nor


SCHEMA = "exo-recall-reversal/1"
METHODS = ("scalp", "ocular", "before_cue")


def first_two(record, held):
    names = record["names"]
    retrieval = (np.flatnonzero(record["condition"] == 2) if "condition" in record
                 else np.arange(len(names)))
    rows = []
    audit = Counter(candidates=len(held), missing_visit=0, artifact=0, boundary=0)
    for name in held:
        pair = retrieval[names[retrieval] == name][:2]
        if len(pair) < 2:
            audit["missing_visit"] += 1
            continue
        angles = record["angles"][pair] % 360
        if angles[0] != angles[1]:
            raise ValueError("Location changed between visits")
        if record["artifact"][pair].any():
            audit["artifact"] += 1
        elif side(angles)[0] < 0:
            audit["boundary"] += 1
        else:
            rows.append(pair)
    return np.asarray(rows, dtype=int).reshape(-1, 2), audit


def sessions(day_cache, next_day_cache, fetch):
    split = json.loads(SOURCE_RESULT.read_bytes())
    same = json.loads(TARGET_LOCK.read_bytes())
    delayed = json.loads(LOCK.read_bytes())
    for cache in (day_cache, next_day_cache):
        cache.mkdir(parents=True, exist_ok=True)
    for person in sorted(map(int, same)):
        record = read_target(day_cache, person, same[str(person)], fetch, split)
        yield "same_day", person, record, record["held"]
    for person in split["test_people"]:
        record = read_day_two(source_file(next_day_cache, person, delayed[str(person)], fetch))
        if not set(split["test_items"]) <= set(record["names"]):
            raise ValueError("Missing held-out object")
        yield "next_day", person, record, split["test_items"]


def window(record, pairs, channels, start, stop):
    ids, data, times = pairs.ravel(), record["data"], record["times"]
    if "condition" in record:
        return paired_window(data, ids, channels, times, start, stop)
    samples = np.flatnonzero((times >= start) & (times < stop))
    if not np.array_equal(times[samples], np.arange(start, stop, 4)):
        raise ValueError("Missing samples in day-two window")
    return data[np.ix_(ids, channels, samples)]


def rank(scores):
    pair = np.asarray(scores).reshape(-1, 2)
    if not np.isfinite(pair).all():
        raise ValueError("Expected finite scores")
    return np.sign(pair[:, 1] - pair[:, 0]).astype(int)  # -1 first, 0 tie, +1 second


def decisions(wave, model):
    scores = ridge_scores(model, posterior(wave))
    return np.column_stack(((scores >= 0).astype(int).reshape(-1, 2), rank(scores)))


def author(channel, model_blob, writable):
    model = load_model(model_blob, "posterior_alpha")
    blocks = []
    with channel:
        while True:
            action, message = channel.recv()
            if action == "stop":
                return
            if action == "pair":
                cohort, person, pairs, wave = message
                if wave.shape != (2 * len(pairs), 8, 200):
                    raise ValueError("Expected two posterior EEG windows per pair")
                blocks.append(dict(cohort=cohort, person=person, pairs=pairs.tolist(),
                                   choices=decisions(wave, model).tolist()))
                channel.send(len(pairs))
            elif action == "seal":
                body = encode(dict(schema=SCHEMA, model_sha256=digest(model_blob), sessions=blocks))
                channel.send((digest(body), program_nor(body)))
            else:
                raise ValueError("Unknown capture command")


def seal(archive, day, next_day, fetch):
    with start_reader(MODELS.read_bytes(), target=author) as (ask, _):
        for cohort, person, record, items in sessions(day, next_day, fetch):
            pairs, _ = first_two(record, items)
            wave = window(record, pairs, record["channels"][:8], 400, 1200)
            if ask("pair", (cohort, person, pairs, wave)) != len(pairs):
                raise ValueError("Incomplete capture")
        commitment, image = ask("seal")
        if digest(read_nor(image)) != commitment:
            raise ValueError("Write differs from sealed decisions")
        atomic_write(archive, image)


def read_bank(archive):
    image = archive.read_bytes()
    expected = (SOURCE_RESULT.parent / "recall-reversal-bank.sha256").read_text().split()[0]
    if digest(image) != expected:
        raise ValueError("Bank differs from the pre-scoring commitment")
    body = json.loads(read_nor(image))
    if body["schema"] != SCHEMA or body["model_sha256"] != digest(MODELS.read_bytes()):
        raise ValueError("Unknown archive or model")
    blocks = {(s["cohort"], s["person"]): s for s in body["sessions"]}
    if len(blocks) != len(body["sessions"]):
        raise ValueError("Repeated participant bank")
    return blocks


def control_scores(record, pairs, cue, models):
    base = window(record, pairs, record["channels"][8:], -200, 0)
    eye_score = ridge_scores(models["ocular"], cue_features(cue, base)["ocular"])
    pre = window(record, pairs, record["channels"][:8], -800, 0)
    pre_score = ridge_scores(models["posterior_alpha"], posterior(pre))
    return eye_score, pre_score


def check_session(block, record, pairs, models):
    if block["pairs"] != pairs.tolist():
        raise ValueError("Capture and scorer trial indices differ")
    cue = window(record, pairs, record["channels"], 400, 1200)
    choices = np.asarray(block["choices"], dtype=int).reshape(-1, 3)
    if not np.array_equal(choices, decisions(cue[:, :8], models["posterior_alpha"])):
        raise ValueError("Restored decisions differ from the source windows")
    eye_score, pre_score = control_scores(record, pairs, cue, models)
    return choices, np.column_stack((choices[:, 2], rank(eye_score), rank(pre_score)))


def balanced(scores, cells, weights):
    """Equal weight for each actual side and each report order, after resampling."""
    result = np.zeros((len(weights), scores.shape[1]))
    valid = np.ones(len(weights), dtype=bool)
    for cell in range(4):
        mask = cells == cell
        w = weights[:, mask]
        n = w.sum(axis=1)
        valid &= n > 0
        weighted = np.einsum("di,ij->dj", w, scores[mask])
        result += weighted / np.maximum(n, 1)[:, None] / 4
    return result[valid]


def summarize(rows, people, items, audit):
    result = dict(counts=dict(audit), people=len(people), held_items=len(items))
    if not rows:
        return dict(result, evidence_criterion_met=False)
    ids, names, cells, right_visit, ranks, both = zip(*rows)
    cells, ranks, right_visit = map(np.asarray, (cells, ranks, right_visit))
    credits = (ranks == right_visit[:, None]).astype(float) + .5 * (ranks == 0)
    scores = balanced(credits, cells, np.ones((1, len(rows))))
    result.update(people_with_reversal=len(set(ids)), items_with_reversal=len(set(names)),
                  scalp_both_threshold_calls_correct=sum(both),
                  cells=[dict(studied=("left", "right")[i // 2], right_report_visit=i % 2 + 1,
                              pairs=int((cells == i).sum()),
                              scalp_hits=int((credits[cells == i, 0] == 1).sum()),
                              scalp_ties=int((credits[cells == i, 0] == .5).sum())) for i in range(4)])
    col = {name: i for i, name in enumerate(items)}
    row = {person: i for i, person in enumerate(people)}
    wp, wi = crossed_weights(len(people), col, dict.fromkeys(items, "ring"), 10000)
    weights = wp[:, [row[i] for i in ids]] * wi[:, [col[n] for n in names]]
    draws = balanced(credits, cells, weights)
    result.update(usable_draws=len(draws), estimates={}, scalp_minus_control={})
    def ci(x):
        return np.quantile(x, [.025, .975]).tolist() if len(x) else None
    for j, method in enumerate(METHODS):
        result["estimates"][method] = dict(hits=int((credits[:, j] == 1).sum()),
                                            ties=int((ranks[:, j] == 0).sum()),
                                            balanced=float(scores[0, j]) if scores.size else None,
                                            ci95=ci(draws[:, j]))
        if j:
            result["scalp_minus_control"][method] = dict(
                delta=float(scores[0, 0] - scores[0, j]) if scores.size else None, ci95=ci(draws[:, 0] - draws[:, j]))
    result["evidence_criterion_met"] = bool(len(draws) >= 9500 and result["estimates"]["scalp"]["ci95"][0] > .5
        and all(m["ci95"][0] > 0 for m in result["scalp_minus_control"].values()))
    return result


def evaluate(archive, day, next_day, fetch):
    blocks = read_bank(archive)
    models = {k: load_model(MODELS.read_bytes(), k) for k in ("posterior_alpha", "ocular")}
    rows, people, audits = defaultdict(list), defaultdict(list), defaultdict(Counter)
    catalog = {}
    for cohort, person, record, held in sessions(day, next_day, fetch):
        items = sorted(held)
        if catalog.setdefault(cohort, items) != items:
            raise ValueError("Inconsistent participant catalogs")
        people[cohort].append(person)
        pairs, audit = first_two(record, held)
        choices, ranks = check_session(blocks.pop((cohort, person)), record, pairs, models)
        report = side(record["clicks"][pairs])
        known = (report >= 0).all(axis=1)
        flip = known & (report[:, 0] != report[:, 1])
        audit.update(stored=len(pairs), unknown_report=int((~known).sum()),
                     same_report=int((known & ~flip).sum()), reversed_report=int(flip.sum()))
        audits[cohort].update(audit)
        for i in np.flatnonzero(flip):
            first = pairs[i, 0]
            actual = int(side(record["angles"][first]))
            second_right = int(report[i, 1] == 1)
            rows[cohort].append((person, record["names"][first], 2 * actual + second_right, 2 * second_right - 1,
                                 ranks[i], int(np.array_equal(choices[i, :2], report[i]))))
    if blocks:
        raise ValueError("Unexpected unscored banks")
    reports = {c: summarize(rows[c], people[c], catalog[c], audits[c]) for c in people}
    return dict(archive_sha256=digest(archive.read_bytes()), cohorts=reports,
                replicated=all(r["evidence_criterion_met"] for r in reports.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("seal", "score"))
    parser.add_argument("archive", type=Path)
    parser.add_argument("day_cache", type=Path)
    parser.add_argument("next_day_cache", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.action == "seal":
        seal(args.archive, args.day_cache, args.next_day_cache, args.fetch)
    else:
        print(dump(evaluate(args.archive, args.day_cache, args.next_day_cache, args.fetch)).decode(), end="")


if __name__ == "__main__":
    main()
