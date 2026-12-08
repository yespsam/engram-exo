"""Match opposite study orders without exposing later free-recall order."""
import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
from itertools import combinations, product
from pathlib import Path

from scipy.stats import binomtest


REV = "d11145061fdd9b8996ce0ccd5ef30690bca560f6"
POOLS = {"wordpool_EN.txt", "wordpool_long_EN.txt", "wordpool_short_EN.txt"}
EVENTS = {"WORD", "REC_WORD", "REC_START", "REC_END"}
TABLE = re.compile(r"sub-([^/]+)/ses-(\d+)/ieeg/sub-\1_ses-\2_task-FR1_events.tsv")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def sources(repo):
    first = {}
    for line in git(repo, "ls-tree", "-r", REV).decode().splitlines():
        header, path = line.split("\t", 1)
        match = TABLE.fullmatch(path)
        if match:
            person, session = match.groups()
            if person not in first or int(session) < first[person][0]:
                first[person] = int(session), header.split()[2]
    if len(first) != 273:
        raise ValueError("Incomplete pinned FR1 tree")
    return first


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cohort(person):
    return ("primary", "replication")[hashlib.sha256(("exo-fr-order-1/" + person).encode()).digest()[0] % 2]


def json_bytes(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


@dataclass
class StudyList:
    pool: str
    positions: dict
    counts: Counter


def parse_list(rows, reveal, *, allowed_pools=POOLS, first_mentions=False):
    words = sorted((r for r in rows if r["trial_type"] == "WORD"), key=lambda r: int(r["serialpos"]))
    if [int(r["serialpos"]) for r in words] != list(range(1, 13)):
        return None, "positions"
    pools = {r["stim_file"].split("/")[-1] for r in words}
    if len(pools) != 1 or not pools.issubset(allowed_pools):
        return None, "pool"
    items = [r["item_name"].strip().upper() for r in words]
    if len(set(items)) != 12 or any(not item or item == "N/A" for item in items):
        return None, "items"
    times = [Decimal(r["onset"]) for r in words]
    starts, ends = ([Decimal(r["onset"]) for r in rows if r["trial_type"] == kind]
                    for kind in ("REC_START", "REC_END"))
    if len(starts) != 1 or len(ends) != 1:
        return None, "recall_window"
    boundaries = times + starts + ends
    if any(x >= y for x, y in zip(boundaries, boundaries[1:])):
        return None, "event_order"
    positions = dict(zip(items, range(1, 13)))
    counts, reports = Counter(), {}
    for r in rows:
        if r["trial_type"] != "REC_WORD":
            continue
        item = r["item_name"].strip().upper()
        time = Decimal(r["onset"])
        if item in positions and starts[0] <= time <= ends[0]:
            counts[item] += 1
            if reveal:
                reports[item] = min(reports.get(item, time), time)
    if reveal:
        return {w: t for w, t in reports.items() if first_mentions or counts[w] == 1}, None
    return StudyList(pools.pop(), positions, counts), None


def read_dataset(repo, reveal=False):
    tables = sources(repo)
    records, excluded = {}, Counter()
    for person, (session, blob) in sorted(tables.items()):
        content = git(repo, "cat-file", "blob", blob).decode("utf-8-sig")
        lists = defaultdict(list)
        for r in csv.DictReader(io.StringIO(content), delimiter="\t"):
            if r["trial_type"] not in EVENTS:
                continue
            if r["subject"] != person or int(r["session"]) != session or r["experiment"] != "FR1":
                raise ValueError("Event identity differs from pinned table")
            number = int(r["list"])
            if number > 0:
                lists[number].append(r)
        for number, rows in lists.items():
            entry, reason = parse_list(rows, reveal)
            if reason:
                excluded[reason] += 1
            else:
                records[person, number] = entry
    return records, dict(tables=len(tables), source_sha256=digest(json_bytes(tables)),
                         eligible_lists=len(records), excluded_lists=dict(excluded))


def match(records, group):
    observations = defaultdict(lambda: ([], []))
    people = set()
    for (person, number), entry in records.items():
        if cohort(person) != group:
            continue
        people.add(person)
        singletons = sorted(w for w, n in entry.counts.items() if n == 1)
        for a, b in combinations(singletons, 2):
            pos = [entry.positions[a], entry.positions[b]]
            reverse = int(pos[0] > pos[1])
            observations[entry.pool, a, b][reverse].append((person, number, pos))

    edges = []
    for (_, a, b), (forward, reverse) in observations.items():
        for (p, n, pos), (q, m, qpos) in product(forward, reverse):
            if p != q:
                key = f"exo-fr-match-1|{a}|{b}|{p}|{n}|{q}|{m}"
                edges.append((digest(key.encode()), a, b, p, n, pos, q, m, qpos))
    used_people, used_words, plan = set(), set(), []
    for _, a, b, p, n, pos, q, m, qpos in sorted(edges):
        if p in used_people or q in used_people or (a, b) in used_words:
            continue
        plan.append(dict(words=[a, b], forward=[p, n, pos], reverse=[q, m, qpos]))
        used_people.update((p, q))
        used_words.add((a, b))
    return plan, dict(people_with_eligible_lists=len(people), candidate_combinations=len(edges),
                      locked_dyads=len(plan), locked_people=len(used_people))


def make_plan(repo):
    records, coverage = read_dataset(repo)
    plan, cohorts = {}, {}
    for group in ("primary", "replication"):
        plan[group], cohorts[group] = match(records, group)
    lock = dict(revision=REV, sources=coverage, cohorts=cohorts, plan_sha256=digest(json_bytes(plan)))
    return plan, lock


def distribution(values):
    frequencies = Counter(values)
    n = len(values)
    return dict(dyads=n, both_follow=frequencies[2], one_follows=frequencies[1],
                both_reverse=frequencies[0], people_follow=sum(values),
                accuracy=sum(values) / (2*n) if n else None)


def score(plan, recalls):
    values, same_slots, interior = [], [], []
    ambiguous = 0
    for question in plan:
        a, b = question["words"]
        score_pair, positions = 0, []
        for direction in ("forward", "reverse"):
            person, number, slots = question[direction]
            report = recalls[person, number]
            if report[a] == report[b]:
                break
            score_pair += (report[a] < report[b]) == (direction == "forward")
            positions.append(set(slots))
        else:
            values.append(score_pair)
            if positions[0] == positions[1]:
                same_slots.append(score_pair)
            if {1, 12}.isdisjoint(positions[0] | positions[1]):
                interior.append(score_pair)
            continue
        ambiguous += 1
    stats = distribution(values)
    concordant, reversed_pairs = stats["both_follow"], stats["both_reverse"]
    decisive = concordant + reversed_pairs
    p = float(binomtest(concordant, decisive, alternative="greater").pvalue) if decisive else 1.0
    return dict(all=stats, tied_time_dyads=ambiguous, one_sided_p=p,
                difference_from_half=stats["accuracy"] - 0.5 if values else None,
                passes=len(values) >= 20 and stats["accuracy"] > 0.5 and p <= 0.05,
                same_slots=distribution(same_slots), interior_only=distribution(interior))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for action in ("lock", "score"):
        cmd = sub.add_parser(action)
        cmd.add_argument("dataset_repo", type=Path)
        cmd.add_argument("private_plan", type=Path)
        if action == "score":
            cmd.add_argument("public_lock", type=Path)
    args = parser.parse_args()
    if args.command == "lock":
        plan, result = make_plan(args.dataset_repo)
        args.private_plan.write_bytes(json_bytes(plan))
    else:
        plan = json.loads(args.private_plan.read_bytes())
        lock = json.loads(args.public_lock.read_bytes())
        if lock["revision"] != REV or digest(json_bytes(plan)) != lock["plan_sha256"]:
            raise ValueError("Unsealed plan or different dataset revision")
        recalls, coverage = read_dataset(args.dataset_repo, reveal=True)
        if coverage != lock["sources"]:
            raise ValueError("Input coverage differs from sealed run")
        groups = {name: score(questions, recalls) for name, questions in plan.items()}
        result = dict(plan_sha256=lock["plan_sha256"], cohorts=groups,
                      replicated=all(groups[name]["passes"] for name in ("primary", "replication")))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
