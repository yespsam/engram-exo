"""Recover an earlier autobiographical account given its author's later retelling."""
import argparse
import csv
import hashlib
import io
import json
import random
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Optional

import numpy as np

from tools.continuity_fork import start_reader
from tools.game_save import encode
from tools.wave_archive import nor_roundtrip


ZIP_SHA = "cd27c69e43a3095eae98bad2d195b1f8ae20c30321160a904d65b9d1d43d385e"
SCHEMA = "exo-narrative-pair/1"
SEED = 712


def terms(text):
    return set(re.findall("[a-z]+", text.lower()))


def similarity(left, right):
    union = left | right
    return Fraction(len(left & right), len(union)) if union else Fraction(0)


def choose(candidates, cue, excluded):
    scores = [similarity(candidate - excluded, cue - excluded) for candidate in candidates]
    if scores[0] == scores[1]:
        return None
    return int(scores[1] > scores[0])


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_table(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ZIP_SHA:
        raise ValueError("Hippocorpus release checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        with archive.open("hcV3-stories.csv") as stream:
            return list(csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")))


@dataclass(frozen=True)
class Case:
    original: dict
    later: dict
    imagined: dict
    other_event: Optional[dict]


def build_cases(rows):
    if len({r["AssignmentId"] for r in rows}) != len(rows):
        raise ValueError("Duplicate assignment ID")
    by_author, retellings, imagined = defaultdict(list), defaultdict(list), defaultdict(list)
    for row in sorted(rows, key=lambda r: r["AssignmentId"]):
        if not (row["story"].strip() and row["summary"].strip() and row["WorkerId"].strip()):
            continue
        kind = row["memType"]
        if kind == "recalled":
            by_author[row["WorkerId"]].append(row)
        elif kind == "retold":
            retellings[row["recAgnPairId"]].append(row)
        elif kind == "imagined":
            imagined[row["recImgPairId"]].append(row)
    counts = Counter(r["memType"] for r in rows)
    with_retest = 0
    cases = []
    for author, originals in by_author.items():
        for original in originals:
            key = original["AssignmentId"]
            summary = original["summary"].strip()
            retest = next((r for r in retellings[key] if r["WorkerId"] == author
                           and r["summary"].strip() == summary), None)
            if retest is None:
                continue
            with_retest += 1
            foil = next((r for r in imagined[key] if r["WorkerId"] != author
                         and r["summary"].strip() == summary), None)
            if foil is None:
                continue
            others = [r for r in originals if r["AssignmentId"] != key
                      and r["summary"].strip() != summary and r["story"].strip() != original["story"].strip()]
            other = max(others, key=lambda r: similarity(terms(summary), terms(r["summary"])), default=None)
            cases.append(Case(original, retest, foil, other))
    cases.sort(key=lambda case: case.original["AssignmentId"])
    if not cases:
        raise ValueError("No complete linked triplets")
    return cases, dict(source_rows=dict(counts), unique_originals_with_retest=with_retest,
                       triplets=len(cases), target_authors=len({c.original["WorkerId"] for c in cases}),
                       with_another_event=sum(c.other_event is not None for c in cases))


def source_worker(channel, snapshot, writable):
    with channel:
        while True:
            command, candidates = channel.recv()
            if command == "stop":
                return
            if command != "archive" or len(candidates) != 2:
                raise ValueError("Expected two accounts")
            channel.send(encode(dict(schema=SCHEMA, candidates=candidates)))


def read_pair(blob, retelling, summary, unrelated):
    packet = json.loads(blob)
    if set(packet) != {"schema", "candidates"} or packet["schema"] != SCHEMA:
        raise ValueError("Invalid narrative archive")
    stories = packet["candidates"]
    if not isinstance(stories, list) or len(stories) != 2 or not all(isinstance(s, str) and s for s in stories):
        raise ValueError("Expected two nonempty candidate texts")
    candidates = [terms(s) for s in stories]
    cue, exclude = terms(retelling), terms(summary)
    masked = choose(candidates, cue, exclude)
    return dict(digests=[digest(s) for s in stories],
                masked=masked, unmasked=choose(candidates, cue, set()),
                unrelated=choose(candidates, terms(unrelated), exclude),
                swapped=choose(candidates[::-1], cue, exclude),
                cue_terms=len(cue - exclude),
                overlap=[len((cue - exclude) & text) for text in candidates])


def reader_worker(channel, snapshot, writable):
    with channel:
        while True:
            command, payload = channel.recv()
            if command == "stop":
                return
            if command != "probe":
                raise ValueError("Expected an archived pair and query")
            channel.send(read_pair(*payload))


def unrelated_queries(cases):
    """Next case in ID order with a different author and a different prompt."""
    queries = []
    for i, case in enumerate(cases):
        for step in range(1, len(cases)):
            other = cases[(i + step) % len(cases)]
            if (other.original["WorkerId"] != case.original["WorkerId"]
                    and other.original["summary"].strip() != case.original["summary"].strip()):
                queries.append(other.later["story"])
                break
        else:
            raise ValueError("Need an unrelated retelling for each control")
    return queries


def cluster_interval(authors):
    groups = np.array([[sum(values), len(values)] for values in authors.values()], dtype=int)
    rng = np.random.default_rng(SEED)
    fractions = []
    for _ in range(50):
        draws = rng.integers(len(groups), size=(100, len(groups)))
        totals = groups[draws].sum(axis=1)
        fractions.extend(totals[:, 0] / totals[:, 1])
    return [round(float(p), 6) for p in np.quantile(fractions, [0.025, 0.975])]


def run(rows):
    cases, selection = build_cases(rows)
    unrelated = unrelated_queries(cases)
    rng = random.Random(SEED)
    trials = []
    with start_reader(None, target=source_worker) as (send, _):
        for i, case in enumerate(cases):
            original = case.original["story"]
            summary = case.original["summary"]
            pairs = {"same_prompt": (original, case.imagined["story"]), "summary_only": (summary, summary)}
            if case.other_event is not None:
                pairs["same_author"] = (original, case.other_event["story"])
            for condition, candidates in pairs.items():
                key = rng.randrange(2)
                displayed = candidates[::-1] if key else candidates
                archive = send("archive", displayed)
                trials.append((i, condition, key, archive, [digest(s) for s in displayed]))

    scores = defaultdict(lambda: defaultdict(Counter))
    checks, words = Counter(), Counter()
    by_author = defaultdict(list)
    with start_reader(None, target=reader_worker) as (probe, _):
        for i, condition, key, archive, expected in trials:
            case = cases[i]
            packet = nor_roundtrip(archive)
            reply = probe("probe", (packet, case.later["story"], case.original["summary"], unrelated[i]))
            if reply["digests"] != expected:
                raise AssertionError("Restored text differs from the input")
            checks["matching_text_digests"] += len(expected)
            checks["restored_archives"] += 1
            answer = reply["masked"]
            if reply["swapped"] != (None if answer is None else 1 - answer):
                raise AssertionError("Answer depends on display position")
            checks["swap_consistent"] += 1
            if condition == "summary_only" and any(reply[k] is not None for k in ("masked", "unmasked", "unrelated")):
                raise AssertionError("Identical candidates yielded a distinction")
            for mode in ("masked", "unmasked", "unrelated"):
                choice = reply[mode]
                label = "tie" if choice is None else ("target" if choice == key else "foil")
                scores[condition][mode][label] += 1
            if condition == "same_prompt":
                by_author[case.original["WorkerId"]].append(int(answer == key))
                words.update(retold_types=reply["cue_terms"], in_original=reply["overlap"][key],
                             in_imagined=reply["overlap"][1 - key])
    return dict(source_zip_sha256=ZIP_SHA, selection=selection, transfer=dict(checks),
                decisions={k: {m: {label: counts[label] for label in ("target", "foil", "tie")}
                               for m, counts in modes.items()} for k, modes in scores.items()},
                target_fraction_author_bootstrap_95=cluster_interval(by_author),
                masked_word_types_by_event=dict(words))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path, help="Official Hippocorpus v3 ZIP file")
    args = parser.parse_args()
    print(json.dumps(run(read_table(args.zip)), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
