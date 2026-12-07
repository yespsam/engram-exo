"""Test whether a sealed EEG decision should toggle a previously confirmed recall bit."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from tools.memory_transfer import dump
from tools.recall_bit import MODELS, digest, load_model
from tools.recall_reversal import METHODS, control_scores, first_two, read_bank, sessions, window
from tools.recognition_objects import crossed_weights
from tools.spatial_recall import side


def update_requests(calls):
    """Two absolute calls can request a toggle without naming its direction correctly."""
    calls = np.asarray(calls)
    if calls.ndim != 2 or calls.shape[1] != 2 or not np.isin(calls, [0, 1]).all():
        raise ValueError("Expected two binary decisions per pair")
    return calls[:, 0] != calls[:, 1]


def fraction(num, den):
    return float(num / den) if den else None


def counts(truth, request):
    tp = int(np.sum(truth & request))
    fp = int(np.sum(~truth & request))
    fn = int(np.sum(truth & ~request))
    tn = int(np.sum(~truth & ~request))
    return dict(correct_update=tp, false_update=fp, missed_update=fn, correct_keep=tn,
                update_precision=fraction(tp, tp + fp), sensitivity=fraction(tp, tp + fn),
                specificity=fraction(tn, tn + fp), final_accuracy=fraction(tp + tn, len(truth)))


def weighted_scores(weights, cells, correct, gain):
    """Score the three methods and the raw-frequency gain on the same valid draws."""
    valid = np.ones(len(weights), dtype=bool)
    macro = np.zeros((len(weights), len(METHODS)))
    for cell in range(4):
        mask = cells == cell
        w = weights[:, mask]
        mass = w.sum(axis=1)
        valid &= mass > 0
        macro += (w @ correct[mask]) / np.maximum(mass, 1)[:, None] / 4
    kept = weights[valid]
    delta = (kept @ gain) / kept.sum(axis=1)
    return np.column_stack([macro[valid], delta])


def summarize(rows, participants, catalog, audit):
    people = np.asarray([row[0] for row in rows])
    names = [row[1] for row in rows]
    first = np.asarray([row[2] for row in rows], dtype=int)
    second = np.asarray([row[3] for row in rows], dtype=int)
    requests = np.asarray([row[4] for row in rows], dtype=bool).reshape(-1, len(METHODS))
    truth = first != second
    final = first[:, None] ^ requests
    correct = (final == second[:, None]).astype(int)
    gains = correct[:, 0] - (first == second).astype(int)
    cells = 2 * first + truth
    estimate = weighted_scores(np.ones((1, len(rows)), dtype=int), cells, correct, gains)
    person_col = {person: i for i, person in enumerate(participants)}
    item_col = {name: i for i, name in enumerate(sorted(catalog))}
    pi = [person_col[p] for p in people]
    ii = [item_col[name] for name in names]
    pw, iw = crossed_weights(len(participants), item_col, dict.fromkeys(catalog, "ring"), 10000)
    batches = []
    for start in range(0, len(pw), 250):
        subset = slice(start, start + 250)
        weights = pw[subset][:, pi] * iw[subset][:, ii]
        batches.append(weighted_scores(weights, cells, correct, gains))
    draws = np.concatenate(batches)
    def interval(values):
        return np.quantile(values, [.025, .975]).tolist() if len(values) else None

    rates, contrasts = {}, {}
    for j, method in enumerate(METHODS):
        table = counts(truth, requests[:, j])
        table["macro4"] = float(estimate[0, j]) if len(estimate) else None
        table["macro4_ci95"] = interval(draws[:, j])
        rates[method] = table
        if j:
            contrasts[method] = dict(delta=float(estimate[0, 0] - estimate[0, j]) if len(estimate) else None,
                                     ci95=interval(draws[:, 0] - draws[:, j]))
    net = dict(delta=fraction(gains.sum(), len(rows)), ci95=interval(draws[:, -1]))
    passed = bool(len(draws) >= 9500 and rates["scalp"]["macro4_ci95"][0] > .5
                  and net["ci95"][0] > 0 and all(c["ci95"][0] > 0 for c in contrasts.values()))
    return dict(people=len(participants), held_items=len(catalog), counts=dict(audit),
                scored=len(rows), changed=int(truth.sum()), stable=int((~truth).sum()),
                both_absolute_directions_correct_on_changed=sum(row[5] for row in rows),
                cells=[dict(first=("left", "right")[i // 2], changed=bool(i % 2),
                            n=int(np.sum(cells == i)), scalp_correct=int(correct[cells == i, 0].sum()))
                       for i in range(4)],
                methods=rates, keep_accuracy=fraction((~truth).sum(), len(rows)),
                scalp_minus_keep=net, scalp_minus_control=contrasts,
                valid_draws=len(draws), meets_criterion=passed)


def evaluate(archive, day, next_day, fetch=False):
    blocks = read_bank(archive)
    models = {k: load_model(MODELS.read_bytes(), k) for k in ("posterior_alpha", "ocular")}
    results, audits, participants, catalogs = defaultdict(list), defaultdict(Counter), defaultdict(list), {}
    for cohort, person, record, held in sessions(day, next_day, fetch):
        if catalogs.setdefault(cohort, sorted(held)) != sorted(held):
            raise ValueError("Inconsistent held-out items")
        participants[cohort].append(person)
        block = blocks.pop((cohort, person))
        pairs, _ = first_two(record, held)
        if pairs.tolist() != block["pairs"]:
            raise ValueError("Archive and behavior indices differ")
        calls = np.asarray(block["choices"], dtype=int).reshape(len(pairs), 3)[:, :2]
        cue = window(record, pairs, record["channels"], 400, 1200)
        control = control_scores(record, pairs, cue, models)
        requests = np.column_stack([update_requests(calls)] +
                                   [update_requests((score >= 0).reshape(-1, 2)) for score in control])
        report = side(record["clicks"][pairs])
        known = (report >= 0).all(axis=1)
        audits[cohort].update(stored=len(pairs), unknown=int(np.sum(~known)))
        for i in np.flatnonzero(known):
            a, b = map(int, report[i])
            both = a != b and np.array_equal(calls[i], report[i])
            results[cohort].append((person, record["names"][pairs[i, 0]], a, b, requests[i], int(both)))
    if blocks or set(participants) != {"same_day", "next_day"}:
        raise ValueError("Cohort coverage differs from the sealed archive")
    summaries = {c: summarize(results[c], people, catalogs[c], audits[c]) for c, people in participants.items()}
    return dict(archive_sha256=digest(archive.read_bytes()), cohorts=summaries,
                eligible_for_automatic_update=all(v["meets_criterion"] for v in summaries.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("day_cache", type=Path)
    parser.add_argument("next_day_cache", type=Path)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    print(dump(evaluate(args.archive, args.day_cache, args.next_day_cache, args.fetch)).decode(), end="")


if __name__ == "__main__":
    main()
