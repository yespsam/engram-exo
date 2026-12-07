"""Match second-session recalls at the same test and cue positions and similar latency."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np
from scipy.optimize import linear_sum_assignment

from tools import pal_confirm as confirm
from tools import pal_expanded as expanded
from tools import pal_report as pal

SOURCES = pal.SOURCES.with_name("pal-dyad-sources.json")
DESIGN = pal.DOCS / "pal-dyad-design.json"
BANKS = pal.DOCS / "pal-dyad-banks.json"
MAX_GAP = 250_000  # microseconds


class Trial(NamedTuple):
    number: int
    query: int
    cue: int
    said: int
    delay: int

    @property
    def bin(self):
        return int(self.delay >= 2_000_000) + int(self.delay >= 3_000_000)


def digest(value):
    payload = json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def people(sources):
    files = json.loads(sources.read_text())
    return sorted(name.split("_")[0][4:] for name in files if name.endswith("_events.tsv"))


def trials(cache, person, sources):
    def read(suffix):
        return expanded.source(cache, person, suffix, sources, session=1)
    meta = json.loads(read("acq-bipolar_ieeg.json").read_text())
    fs = meta["SamplingFrequency"]
    events = pal.tsv(read("events.tsv"))
    omitted = expanded.outside_recording(events, fs, meta["RecordingDuration"])
    events = [r for r in events if int(r["list"]) not in omitted]
    truth, _, _ = pal.assess(events, fs)
    numbers, _, cue, voice = expanded.clocks(events, fs)
    starts = {}
    for n, _, _, speech in pal.phase_rows(events):
        for row in speech:
            starts.setdefault((n, int(row["probepos"])-1), int(row["sample"]))
    idx = {n:i for i,n in enumerate(numbers)}
    result = []
    missing = 0
    for number, query, prompted, said in truth:
        i = 6*idx[number] + query
        if voice[i] < 0 or voice[i] != starts[number, query]:
            missing += 1
            continue
        delay = int(round(1e6 * (voice[i] - cue[i]) / fs))
        result.append(Trial(number, query, prompted, said, delay))
    return result, dict(outside_lists=sorted(omitted), clock_mismatches=missing)


def matched_trials(left, right):
    """Maximum-cardinality one-to-one trial matching, then minimum total latency gap."""
    if not left or not right:
        return [], 0
    penalty = (min(len(left), len(right))+1) * (MAX_GAP+1)
    cost = np.full((len(left), len(right)), penalty, dtype=np.int64)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            gap = abs(a.delay-b.delay)
            if (a.query == b.query and a.cue == b.cue and a.bin == b.bin and gap <= MAX_GAP
                    and (a.said == a.cue) != (b.said == b.cue)):
                cost[i,j] = gap
    ii, jj = linear_sum_assignment(cost)
    pairs = [(int(i),int(j)) for i,j in zip(ii,jj) if cost[i,j] < penalty]
    return pairs, int(sum(cost[i,j] for i,j in pairs))


def enroll(cache, sources=SOURCES):
    records = {}
    inventory = {}
    for p in people(sources):
        rows, checks = trials(cache, p, sources)
        records[p] = rows
        inventory[p] = dict(reports=len(rows), intrusions=sum(t.cue != t.said for t in rows),
                            trials_sha256=digest(rows), **checks)
    ids = sorted(records)
    left, right = ids[::2], ids[1::2]
    matches = {}
    # A single additional pair dominates the maximum total latency cost of all dyads.
    scale = (1 + sum(map(len, records.values()))) * (MAX_GAP+1)
    costs = np.zeros((len(left), len(right)), dtype=np.int64)
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            pairs, gap = matched_trials(records[a], records[b])
            costs[i,j] = gap - scale * len(pairs)
            matches[a,b] = pairs
    ii, jj = linear_sum_assignment(costs)
    dyads = []
    for i, j in zip(ii,jj):
        a,b = left[i],right[j]
        if matches[a,b]:
            dyads.append(dict(people=[a,b], pairs=matches[a,b]))
    return records, dict(inventory=inventory, dyads=dyads)


def standardized(row):
    return (row - row.mean()) / max(1e-8, row.std())


def assign(left, right, a, b):
    """Score the reported assignment against exchanging the two list positions."""
    x, y = standardized(left), standardized(right)
    return float(pal.credits((x[a]-x[b]) - (y[a]-y[b])))


def noncue_first(scores, t):
    row = scores.copy()
    row[t.cue] = -np.inf
    return float(pal.first_credit(row, t.said))


def freeze(directory, design):
    ledger = {}
    for p, v in design["inventory"].items():
        if v["reports"]:
            entry = {m:pal.common.fingerprint(directory / f"{p}-{m}.nor") for m in expanded.MODES}
            archive = expanded.read_archive(directory, p, entry, session=1)
            for method, scores in archive["scores"].items():
                entry[method+"_decisions"] = pal.decision_digest(scores)
                if not np.isfinite(scores).all():
                    raise ValueError(f"Invalid signal scores for {p}")
            ledger[p] = entry
    return ledger


def evaluate(cache, directory):
    records, design = enroll(cache)
    if digest(design) != digest(json.loads(DESIGN.read_text())):
        raise ValueError("Pair identities or trial enrollment changed")
    ledger = json.loads(BANKS.read_text())
    clocks = json.loads(expanded.MODEL.read_text())["clocks"]
    scores = {}
    intrusions = {}
    for p, entry in ledger.items():
        archive = expanded.read_archive(directory, p, entry, session=1)
        methods = archive["scores"]
        if any(pal.decision_digest(s) != entry[m+"_decisions"] for m,s in methods.items()):
            raise ValueError(f"Candidate rankings changed for {p}")
        scores[p] = []
        tally = Counter(n=0, voice=0., baseline=0., clock=0.)
        for t in records[p]:
            i, j = archive["index"][t.number], t.query
            if not archive["valid"][i,j]:
                raise ValueError(f"No speech anchor for {p} {t}")
            row = {m:s[i,j] for m,s in methods.items()}
            row["clock"] = np.asarray(clocks["all"][t.bin][j])
            scores[p].append(row)
            if t.said != t.cue:
                tally["n"] += 1
                for m in methods:
                    tally[m] += noncue_first(row[m], t)
                tally["clock"] += noncue_first(np.asarray(clocks["error"][t.bin][j]), t)
        intrusions[p] = dict(tally)

    dyads = []
    gaps = []
    for group in design["dyads"]:
        a,b = group["people"]
        counts = Counter(n=0, voice=0., baseline=0., clock=0., faster=0.)
        for i,j in group["pairs"]:
            x,y = records[a][i], records[b][j]
            for m in ("voice", "baseline", "clock"):
                counts[m] += assign(scores[a][i][m], scores[b][j][m], x.said, y.said)
            direction = (y.delay-x.delay) if x.said == x.cue else (x.delay-y.delay)
            counts["faster"] += float(pal.credits(direction))
            counts["n"] += 1
            gaps.append(abs(x.delay-y.delay))
        dyads.append(dict(people=[a,b], **counts))
    if not dyads:
        raise ValueError("No eligible dyads")
    if any(g["clock"] != .5*g["n"] for g in dyads):
        raise ValueError("Matched timing control can distinguish assignments")

    def summary(groups, names):
        return dict(n=sum(g["n"] for g in groups),
                    hits={m:sum(g[m] for g in groups) for m in names},
                    equal={m:float(np.mean([g[m]/g["n"] for g in groups])) for m in names})
    def reference(groups, comparator):
        return confirm.exact([(g["voice"]-comparator(g))/g["n"] for g in groups])
    paired = summary(dyads, ("voice","baseline","clock","faster"))
    usable = [g for g in intrusions.values() if g["n"]]
    specific = summary(usable, ("voice","baseline","clock"))
    refs = dict(paired_chance=reference(dyads, lambda g:.5*g["n"]),
                paired_faster=reference(dyads, lambda g:g["faster"]),
                specific_chance=reference(usable, lambda g:.2*g["n"]),
                specific_clock=reference(usable, lambda g:g["clock"]))
    passed = (len(dyads)>=8 and paired["n"]>=40 and len(usable)>=10 and specific["n"]>=65
              and all(r["p"]<=.05 for r in refs.values()))
    return dict(paired=paired, dyads=dyads, intrusion_five=specific, participants=intrusions,
                median_gap_ms=float(np.median(gaps)/1000), max_gap_ms=max(gaps)/1000,
                references=refs, passed=bool(passed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb", required=True)
    for name in ("fetch", "enroll", "seal", "freeze", "score"):
        sub = verbs.add_parser(name)
        if name != "freeze":
            sub.add_argument("cache", type=Path)
        if name in ("seal", "freeze", "score"):
            sub.add_argument("directory", type=Path)
        if name == "seal":
            sub.add_argument("person")
    args = parser.parse_args()
    if args.verb == "fetch":
        pal.common.fetch(args.cache, SOURCES)
        return
    if args.verb == "seal":
        result = expanded.seal_one(args.cache, args.directory, args.person, SOURCES,
                                   require_recording=True, session=1)
    elif args.verb == "enroll":
        _, result = enroll(args.cache)
    elif args.verb == "freeze":
        result = freeze(args.directory, json.loads(DESIGN.read_text()))
    else:
        result = evaluate(args.cache, args.directory)
    print(json.dumps(result, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
