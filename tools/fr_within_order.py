"""Find within-person, cross-session reversals in study order, then score first recall order."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from decimal import Decimal
from itertools import combinations, product
from pathlib import Path

from scipy.stats import binomtest

from tools.fr_order import EVENTS, POOLS, REV, TABLE, digest, git, json_bytes, parse_list


LANG = {p: "EN" for p in POOLS}
LANG.update({"wordpool_SP.txt": "SP", "wordpool_long_SP.txt": "SP", "wordpool_short_SP.txt": "SP"})
CATEGORIES = ("follows_both", "reverses_both", "unchanged", "unresolved")


def repeated_sources(repo):
    by_person = defaultdict(dict)
    for line in git(repo, "ls-tree", "-r", REV).decode().splitlines():
        header, path = line.split("\t", 1)
        m = TABLE.fullmatch(path)
        if m:
            by_person[m[1]][int(m[2])] = header.split()[2]
    multi = {person: sessions for person, sessions in by_person.items() if len(sessions) > 1}
    if len(multi) != 160 or sum(map(len, multi.values())) != 440:
        raise ValueError("Unexpected multi-session inventory at pinned revision")
    return multi


def lists_for(repo, person, session, blob):
    text = git(repo, "cat-file", "blob", blob).decode("utf-8-sig")
    lists = defaultdict(list)
    for r in csv.DictReader(io.StringIO(text), delimiter="\t"):
        if r["trial_type"] not in EVENTS:
            continue
        if r["subject"] != person or int(r["session"]) != session or r["experiment"] != "FR1":
            raise ValueError("Row identity differs from pinned source")
        number = int(r["list"])
        if number > 0:
            lists[number].append(r)
    return lists


def relaxed_list(rows):
    words = [r for r in rows if r["trial_type"] == "WORD"]
    pools = {r["stim_file"].split("/")[-1] for r in words}
    if len(pools) != 1 or not pools <= LANG.keys():
        return None
    positions = Counter(int(r["serialpos"]) for r in words)
    names = Counter(r["item_name"].strip().upper() for r in words)
    items = {r["item_name"].strip().upper(): (int(r["serialpos"]), Decimal(r["onset"]))
             for r in words if positions[int(r["serialpos"])] == 1 and int(r["serialpos"]) > 0
             and names[r["item_name"].strip().upper()] == 1 and r["item_name"].strip().upper() not in ("", "N/A")}
    counts = Counter(r["item_name"].strip().upper() for r in rows if r["trial_type"] == "REC_WORD")
    return pools.pop(), items, counts


def candidates(entries):
    """Index each pair by language, word identity and study direction within one person."""
    seen = defaultdict(lambda: ([], []))
    for (session, number), (pool, items, counts) in entries.items():
        for a, b in combinations(sorted(items), 2):
            pa, ta = items[a]
            pb, tb = items[b]
            if ta == tb or (pa < pb) != (ta < tb):
                continue
            direction = int(pa > pb)
            seen[LANG[pool], a, b][direction].append(
                (session, number, counts[a] > 0 and counts[b] > 0, counts[a] == counts[b] == 1))
    exposures, singles, trials = 0, 0, []
    for (_, a, b), (forward, reverse) in seen.items():
        for left, right in product(forward, reverse):
            if left[0] == right[0]:
                continue
            exposures += 1
            if left[2] and right[2]:
                singles += int(left[3] and right[3])
                first, second = sorted((left, right))
                trials.append([first[0], first[1], second[0], second[1], a, b, first == left])
    return exposures, singles, sorted(trials)


def choose(person, trials):
    def rank(row):
        return digest("|".join(map(str, ["exo-fr-within-1", person, *row[:6]])).encode())
    return min(trials, key=rank)


def presentation_key(lists):
    words = sorted((number, int(r["serialpos"]), r["item_name"].strip().upper(), str(Decimal(r["onset"]).normalize()))
                   for number, rows in lists.items() for r in rows if r["trial_type"] == "WORD")
    return digest(json_bytes(words))


def make_plan(repo):
    sources = repeated_sources(repo)
    people, combinations_count = Counter(), Counter()
    list_stats, exclusions = Counter(duplicate_sessions=0), Counter()
    ledger, selected = {}, {}
    for person, sessions in sorted(sources.items()):
        seen_logs, strict, broad = set(), {}, {}
        for session, blob in sorted(sessions.items()):
            lists = lists_for(repo, person, session, blob)
            signature = presentation_key(lists)
            if signature in seen_logs:
                list_stats["duplicate_sessions"] += 1
                continue
            seen_logs.add(signature)
            for number, rows in lists.items():
                key = session, number
                loose = relaxed_list(rows)
                if loose is not None:
                    broad[key] = loose
                entry, reason = parse_list(rows, False, allowed_pools=LANG.keys())
                if reason:
                    exclusions[reason] += 1
                    continue
                # Verified lists have strict agreement between serial position and presentation time.
                strict[key] = (entry.pool, {w: (pos, pos) for w, pos in entry.positions.items()}, entry.counts)
        list_stats["strict_lists"] += len(strict)
        list_stats["broad_lists"] += len(broad)
        exposed, singles, possible = candidates(strict)
        _, _, permissive = candidates(broad)
        if not set(map(tuple, possible)) <= set(map(tuple, permissive)):
            raise ValueError("Relaxed inventory lost a verified trial")
        for key, count in (("opposite_exposure", exposed), ("both_recalled", len(possible)),
                           ("each_mentioned_once", singles), ("relaxed_both_recalled", len(permissive))):
            people[key] += int(count > 0)
            combinations_count[key] += count
        if possible:
            ledger[person] = possible
            selected[person] = choose(person, possible)
    plan = dict(all_trials=ledger, selected=selected)
    lock = dict(revision=REV, people_searched=len(sources), sessions_searched=sum(map(len, sources.values())),
                sources_sha256=digest(json_bytes(sources)), lists=dict(list_stats),
                excluded_lists=dict(exclusions), people=dict(people), comparisons=dict(combinations_count),
                plan_sha256=digest(json_bytes(plan)), selected_sha256=digest(json_bytes(selected)))
    return plan, lock


def category(row, reports):
    s, n, t, m, a, b, a_first_in_study = row
    first, second = reports[s, n], reports[t, m]
    if first[a] == first[b] or second[a] == second[b]:
        return "unresolved"
    a_first, a_later = first[a] < first[b], second[a] < second[b]
    if a_first == a_later:
        return "unchanged"
    return "follows_both" if a_first == a_first_in_study else "reverses_both"


def tallies(counts):
    return {key: counts[key] for key in CATEGORIES}


def repeated_schedules(repo, sources):
    """Flag later presentations of the same complete word sequence across sessions."""
    repeated = set()
    for person, sessions in sources.items():
        seen_sessions, prior_lists = set(), set()
        for session, blob in sorted(sessions.items()):
            lists = lists_for(repo, person, session, blob)
            fingerprint = presentation_key(lists)
            if fingerprint in seen_sessions:
                continue
            seen_sessions.add(fingerprint)
            current = set()
            for number, rows in lists.items():
                words = sorted((r for r in rows if r["trial_type"] == "WORD"),
                               key=lambda r: int(r["serialpos"]))
                if [int(r["serialpos"]) for r in words] != list(range(1, 13)):
                    continue
                sequence = tuple(r["item_name"].strip().upper() for r in words)
                if sequence in prior_lists:
                    repeated.add((person, session, number))
                current.add(sequence)
            prior_lists.update(current)
    return repeated


def omit_repeated(plan, repeated):
    remaining, selected = {}, {}
    for person, trials in plan["all_trials"].items():
        kept = [row for row in trials if (person, row[0], row[1]) not in repeated
                and (person, row[2], row[3]) not in repeated]
        if kept:
            remaining[person] = kept
            selected[person] = choose(person, kept)
    return dict(all_trials=remaining, selected=selected)


def analyze(repo, plan, lock, omit_repeated_schedules=False):
    sources = repeated_sources(repo)
    if (lock["revision"] != REV or lock["sources_sha256"] != digest(json_bytes(sources))
            or lock["plan_sha256"] != digest(json_bytes(plan))
            or lock["selected_sha256"] != digest(json_bytes(plan["selected"]))):
        raise ValueError("Source or plan disagrees with public lock")
    extra = {}
    if omit_repeated_schedules:
        repeated = repeated_schedules(repo, sources)
        filtered = omit_repeated(plan, repeated)
        extra = dict(posthoc=True, people_with_repeated_schedules=len({r[0] for r in repeated}),
                     repeated_later_lists=len(repeated), filtered_sha256=digest(json_bytes(filtered)),
                     original_selected_retained=sum(question == filtered["selected"].get(person)
                                                    for person, question in plan["selected"].items()))
        plan = filtered
    primary, total, ever = Counter(), Counter(), Counter()
    for person, trials in plan["all_trials"].items():
        needed = defaultdict(set)
        for s, n, t, m, *_ in trials:
            needed[s].add(n)
            needed[t].add(m)
        reports = {}
        for session, numbers in needed.items():
            lists = lists_for(repo, person, session, sources[person][session])
            for number in numbers:
                report, reason = parse_list(lists[number], True, allowed_pools=LANG.keys(), first_mentions=True)
                if reason:
                    raise ValueError("A sealed source list no longer passes validation")
                reports[session, number] = report
        counts = Counter(category(row, reports) for row in trials)
        primary[category(plan["selected"][person], reports)] += 1
        total.update(counts)
        ever.update(counts.keys())
        ever["changed"] += int(counts["follows_both"] + counts["reverses_both"] > 0)
    changed = primary["follows_both"] + primary["reverses_both"]
    usable = changed + primary["unchanged"]
    p = float(binomtest(primary["follows_both"], changed, alternative="greater").pvalue) if changed else 1.0
    ci = binomtest(changed, usable).proportion_ci(method="exact") if usable else None
    return dict(plan_sha256=lock["plan_sha256"], primary=tallies(primary), primary_changed=changed,
                primary_usable=usable, primary_changed_fraction=changed/usable if usable else None,
                primary_changed_ci95=list(map(float, ci)) if ci else None, primary_directional_p=p,
                directional_test_passes=usable >= 20 and primary["follows_both"] > primary["reverses_both"] and p <= 0.05,
                all_comparisons=tallies(total), distinct_people_by_outcome=tallies(ever),
                people_who_changed_at_least_once=ever["changed"], **extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("lock", "score"):
        cmd = sub.add_parser(action)
        cmd.add_argument("repo", type=Path)
        cmd.add_argument("private_plan", type=Path)
        if action == "score":
            cmd.add_argument("public_lock", type=Path)
            cmd.add_argument("--drop-repeated-lists", action="store_true", help="Post hoc schedule sensitivity check")
    args = parser.parse_args()
    if args.action == "lock":
        plan, result = make_plan(args.repo)
        args.private_plan.write_bytes(json_bytes(plan))
    else:
        result = analyze(args.repo, json.loads(args.private_plan.read_bytes()), json.loads(args.public_lock.read_bytes()),
                         omit_repeated_schedules=args.drop_repeated_lists)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
