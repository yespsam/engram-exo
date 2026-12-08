"""Compare one and two independent encoding templates on the same third-session EEG."""
import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import ANNEX_REV, Unusable, blob_index
from tools.fr_order import REV, digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_visible import (comparison, credit, patterns, prefix, repeated_sources, session_reader,
                              study_lists, unique_occurrences)


METHODS = ("first", "second", "combined", "wrong_word", "pre")


def prior_lists(previous):
    excluded = defaultdict(lambda: defaultdict(set))
    for entry in previous:
        for row in entry["rows"]:
            for q in row["items"]:
                for session, field in zip(row["sessions"], ("source", "query")):
                    excluded[row["person"]][session].update(n for n, _ in q[field])
    return excluded


def visits(repo, tree, person, sessions, excluded):
    result = {}
    seen = set()
    for session, blob in sorted(sessions.items()):
        stem = prefix(person, session) + "_acq-bipolar"
        if not all(stem+end in tree for end in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
            continue
        lists, reset = study_lists(repo, person, session, blob)
        if reset:
            continue
        omit = set(excluded.get(session, set()))
        for n, block in sorted(lists.items()):
            seq = tuple(block["words"])
            if seq in seen:
                omit.add(n)
            seen.add(seq)
        result[session] = unique_occurrences(lists, omit, set())
    return result


def item(words, maps):
    names, slots = [], []
    for mapping in maps:
        ordered = sorted(words, key=lambda w: mapping[w][:2])
        names.append(ordered)
        slots.append([list(mapping[w][:2]) for w in ordered])
    return dict(slots=slots, align_second=[names[1].index(w) for w in names[0]],
                answers=[names[0].index(w) for w in names[2]])


def blocks_for(person, sessions, maps):
    shared = set.intersection(*(set(m) for m in maps))
    cells = defaultdict(list)
    for w in sorted(shared):
        if len({m[w][2] for m in maps}) == 1:
            cells[maps[2][w][2],maps[2][w][1]].append(w)
    choices = []
    for cell in cells.values():
        for a,b in combinations(cell,2):
            if any(m[a][0] == m[b][0] for m in maps):
                continue
            early = [m[a][0] < m[b][0] for m in maps]
            direction = (early[0]==early[2], early[1]==early[2])
            key = "|".join(map(str, ("exo-fr-three-v1",person,*sessions,a,b)))
            choices.append((digest(key.encode()),(a,b),direction))
    choices.sort()
    ordered = defaultdict(list)
    for _,words,dirs in choices:
        ordered[dirs].append(words)
    used, blocks = set(), []
    for _,one,dirs in choices:
        if used.intersection(one):
            continue
        for two in ordered[(not dirs[0],not dirs[1])]:
            if used.intersection(two) or len(set(one+two)) != 4:
                continue
            if any(len({m[w][0] for w in one+two}) != 4 for m in maps):
                continue
            blocks.append([item(one,maps),item(two,maps)])
            used.update(one+two)
            break
        if len(blocks) == 3:
            break
    return blocks


def make_plan(repo, previous_path):
    previous = json.loads(previous_path.read_bytes())
    prev_lock = json.loads((DOCS/"fr-visible-lock.json").read_bytes())
    if digest(json_bytes(previous)) != prev_lock["ledger_sha256"]:
        raise ValueError("Previous ledger differs from its public commitment")
    excluded = prior_lists(previous)
    tree = blob_index(repo, REV)
    out = {}
    for person, sessions in sorted(repeated_sources(repo).items()):
        if len(sessions) < 3:
            continue
        visit = visits(repo, tree, person, sessions, excluded[person])
        for triple in combinations(sorted(visit),3):
            blocks = blocks_for(person, triple, [visit[s] for s in triple])
            if blocks:
                out[person] = dict(sessions=list(triple),blocks=blocks)
                break
    return out


def enrollment(plan):
    count = sum(len(v["blocks"]) for v in plan.values())
    return dict(revision=REV, people=len(plan),blocks=count,queries=4*count,
                plan_sha256=digest(json_bytes(plan)))


def unit(vector):
    values = np.ravel(vector)
    norm = np.linalg.norm(values)
    if norm <= 1e-12 or not np.isfinite(norm):
        raise Unusable("flat_or_cancelled_vector")
    return values/norm


def compare_patterns(packs, align):
    leads = sorted(set.intersection(*(set(keys) for keys, _, _ in packs)))
    if len(leads)<4:
        raise Unusable("too_few_common_channels")

    def vectors(pack, epochs):
        cols = [pack[0][name] for name in leads]
        out = []
        for raw in epochs[:,cols,:]:
            out.append(unit(raw - raw.mean()))
        return np.stack(out)

    x, y, q = [vectors(pack,pack[1]) for pack in packs]
    r = vectors(packs[2],packs[2][2])
    y = y[align]
    merged = np.stack([unit(a+b) for a,b in zip(x,y)])
    wrong = np.stack([unit(a+b) for a,b in zip(x,y[::-1])])
    def similarities(query, reference):
        return [[round(float(np.sum(t*z)),12) for z in reference] for t in query]
    return dict(channels=len(leads), first=similarities(q,x),second=similarities(q,y),
                combined=similarities(q,merged),wrong_word=similarities(q,wrong),pre=similarities(r,merged))


def prepare(repo, plan, cache, workers):
    tree = blob_index(repo,REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX_REV).items() if k.endswith(".edf.log.rmet")}
    source = repeated_sources(repo)
    def run(person):
        case = plan[person]
        sessions = case["sessions"]
        data = [study_lists(repo,person,s,source[person][s]) for s in sessions]
        readers, rows = [], []
        try:
            for s in sessions:
                readers.append(session_reader(repo,tree,versions,cache,person,s))
        except Unusable as e:
            rows = [dict(status=str(e)) for _ in case["blocks"]]
        else:
            for block in case["blocks"]:
                try:
                    vals = []
                    for q in block:
                        packs = [patterns(rd,*d,slots,i==2)
                                 for i,(rd,d,slots) in enumerate(zip(readers,data,q["slots"]))]
                        vals.append(compare_patterns(packs,q["align_second"]))
                except Unusable as e:
                    rows.append(dict(status=str(e)))
                else:
                    rows.append(dict(status="usable",values=vals))
        receipts = {str(s):dict(spec=rd[0].source.spec, parts=rd[0].source.parts)
                    for s,rd in zip(sessions,readers)}
        return person,dict(blocks=rows,receipts=receipts)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(run,sorted(plan)))


def seal(plan, ledger):
    if plan.keys()!=ledger.keys():
        raise ValueError("Missing participants")
    status = Counter()
    electrodes, people, parts = [], set(), set()
    for p,row in ledger.items():
        if len(row["blocks"]) != len(plan[p]["blocks"]):
            raise ValueError("Missing scheduled blocks")
        for block in row["blocks"]:
            status[block["status"]] += 1
            if block["status"]=="usable":
                people.add(p)
                electrodes.extend(v["channels"] for v in block["values"])
        for r in row["receipts"].values():
            parts.update((r["spec"]["annex"],k) for k in r["parts"])
    return dict(plan_sha256=enrollment(plan)["plan_sha256"],ledger_sha256=digest(json_bytes(ledger)),
                revision=REV,annex_revision=ANNEX_REV,block_outcomes=dict(status),usable_people=len(people),
                usable_queries=4*status["usable"],channels=[min(electrodes),max(electrodes)] if electrodes else [],
                range_count=len(parts),range_bytes=sum(int(b)-int(a)+1 for _,k in parts for a,b in [k.split("-")]))


def evaluate(plan, ledger):
    scores = defaultdict(list)
    hits = Counter()
    n = 0
    for p,row in sorted(ledger.items()):
        per = defaultdict(list)
        for block,scheduled in zip(row["blocks"],plan[p]["blocks"]):
            if block["status"]!="usable":
                continue
            for q,val in zip(scheduled,block["values"]):
                for method in METHODS:
                    score, _ = credit(val[method],q["answers"])
                    per[method].append(score)
                    hits[method] += score*2
                n += 2
        if per:
            for method in METHODS:
                scores[method].append(float(np.mean(per[method])))
    means = {m:np.asarray(scores[m]) for m in METHODS}
    diff = means["combined"]-means["first"]
    contrasts = {key:comparison((means["combined"]-baseline).tolist()) for key,baseline in
                 [("first",means["first"]),("second",means["second"]),("wrong_word",means["wrong_word"]),
                  ("pre",means["pre"]),("half",.5)]}
    interval = None
    if len(diff):
        samples = np.random.default_rng(1403).choice(diff,size=(10000,len(diff)),replace=True)
        interval = [round(float(x),8) for x in np.quantile(samples.mean(axis=1),[.025,.975])]
    def positive(key):
        return contrasts[key]["difference"] is not None and contrasts[key]["difference"]>0 and contrasts[key]["p"]<=.05
    improvement = len(diff)>=20 and positive("first")
    return dict(people=len(diff),queries=n,
                methods={m:dict(correct_equivalent=hits[m],person_accuracy=float(means[m].mean()) if len(diff) else None)
                         for m in METHODS},combined_minus=contrasts,paired_bootstrap95=interval,
                improved_over_first=improvement,
                supports_two_word_specific_observations=improvement and all(positive(k) for k in ("second","wrong_word","pre","half")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    for name,fields in [("plan",["repo","previous","plan"]),
                        ("prepare",["repo","plan","plan_lock","cache","ledger"]),
                        ("score",["plan","plan_lock","ledger","feature_lock"])]:
        cmd = sub.add_parser(name)
        for f in fields:
            cmd.add_argument(f,type=Path)
        if name=="prepare":
            cmd.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    if args.action=="plan":
        plan = make_plan(args.repo,args.previous)
        args.plan.write_bytes(json_bytes(plan))
        result = enrollment(plan)
    else:
        plan = json.loads(args.plan.read_bytes())
        if enrollment(plan)!=json.loads(args.plan_lock.read_bytes()):
            raise ValueError("Question set differs from commitment")
        if args.action=="prepare":
            ledger = prepare(args.repo,plan,args.cache,args.workers)
            args.ledger.write_bytes(json_bytes(ledger))
            result = seal(plan,ledger)
        else:
            ledger = json.loads(args.ledger.read_bytes())
            if seal(plan,ledger)!=json.loads(args.feature_lock.read_bytes()):
                raise ValueError("Feature ledger differs from commitment")
            result = evaluate(plan,ledger)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
