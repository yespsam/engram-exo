"""Test stable-control correction on one held-out FR1 visit pair per participant."""
import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import ANNEX_REV
from tools.fr_onset import ci, verified
from tools.fr_order import REV, digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_same_word_report import prepare
from tools.fr_same_word_report_inventory import eligible_maps, sources_and_exclusions
from tools.fr_visible import comparison, win

SALT = "exo-fr-stable-control-v1"


def rank(*fields):
    return digest(json_bytes([SALT,*fields]))


def choose(options):
    half = len(options)//2
    forced_early = sum(set(by_direction)=={0} for by_direction in options.values())
    flexible = sorted((p for p,d in options.items() if len(d)==2),key=lambda p:rank(p))
    need = half-forced_early
    if len(options)%2 or not 0<=need<=len(flexible):
        raise ValueError("Cannot form the balanced cohort")
    use_early = set(flexible[:need])
    chosen = []
    for p,by_direction in sorted(options.items()):
        label = next(iter(by_direction)) if len(by_direction)==1 else int(p not in use_early)
        chosen.append(min(by_direction[label],key=lambda q:rank(p,q["sessions"],q["words"][q["target"]],q["words"][1-q["target"]])))
    return chosen


def make_plan(repo,rep,root,previous):
    old = verified(previous,DOCS/"fr-same-word-report-plan.json","plan_sha256")
    excluded = {q["person"] for q in old["targets"]} | set(old["donors"])
    sources,rep_ids = sources_and_exclusions(repo,rep)
    options = defaultdict(lambda:defaultdict(list))
    for p,maps in eligible_maps(repo,root,sources,rep_ids):
        if p in excluded:
            continue
        for a,b in combinations(sorted(maps),2):
            first,second = maps[a],maps[b]
            shared = sorted(w for w in first.keys() & second.keys() if first[w][1:4]==second[w][1:4])
            controls = [w for w in shared if first[w][-1]==second[w][-1]]
            for word in shared:
                if first[word][-1]==second[word][-1]:
                    continue
                for control in controls:
                    if any(m[word][0]==m[control][0] for m in (first,second)):
                        continue
                    words = sorted([word,control])
                    label = second[word][-1]
                    slots = [[list(m[w][:2]) for w in words] for m in (first,second)]
                    options[p][label].append(dict(person=p,sessions=[a,b],words=words,slots=slots,
                                                  target=words.index(word),late=label,stable=first[control][-1]))
    return dict(donors=old["donors"],targets=choose(options))


def credits(scores,q):
    deltas = scores[1,:,:2]-scores[0,:,:2]
    target,other = deltas[q["target"]],deltas[1-q["target"]]
    sign = 2*q["late"]-1
    adjusted = (target-other)*sign
    raw = target*sign
    onset = sum(win(-a)+win(b) for a,b in scores[:,:,2:].reshape(4,2))
    return dict(post=win(adjusted[0]),pre=win(adjusted[1]),raw_post=win(raw[0]),raw_pre=win(raw[1]),onset=onset/8)


def evaluate(plan,ledger):
    qs = plan["targets"]
    rows = ledger["targets"]
    if len(set(q["person"] for q in qs))!=len(qs) or len(rows)!=len(qs):
        raise ValueError("Expected one question per participant")
    rates = defaultdict(list)
    directions = {s:dict(people=0,correct=0.) for s in ("early","late")}
    for i,(group,q) in enumerate(zip(rows,qs)):
        if group["person"]!=q["person"] or len(group["rows"])!=1 or group["rows"][0]["index"]!=i:
            raise ValueError("Ledger does not match plan")
        r = group["rows"][0]
        if r["status"]!="usable":
            continue
        x = np.asarray(r["scores"])
        if x.shape!=(2,2,4) or not np.isfinite(x).all() or any(q[k] not in (0,1) for k in ("late","stable","target")):
            raise ValueError("Invalid decisions or answers")
        result = credits(x,q)
        by = directions["late" if q["late"] else "early"]
        by["people"] += 1
        by["correct"] += result["post"]
        for k,v in result.items():
            rates[k].append(v)
    if not rates:
        return dict(people=0,visit_pairs=0,gate=False)
    n = len(rates["post"])
    methods = {}
    for k,values in rates.items():
        scale = 8 if k=="onset" else 1
        methods[k] = dict(credit=sum(values)*scale,decisions=n*scale,mean=float(np.mean(values)),interval=ci(values))
    post = np.asarray(rates["post"])
    tests = {k:dict(**comparison(d.tolist()),interval=ci(d)) for k,d in (("chance",post-.5),("pre",post-rates["pre"]))}
    return dict(people=n,visit_pairs=n,methods=methods,comparisons=tests,directions=directions,
                majority_direction=max(d["people"] for d in directions.values())/n,
                gate=n>=20 and all(t["difference"]>0 and t["p"]<=.05 for t in tests.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","rep","root","previous","output")),("prepare",("repo","plan","cache","output")),
                      ("score",("plan","ledger"))):
        child = sub.add_parser(cmd)
        for name in names:
            child.add_argument(name,type=Path)
        if cmd=="prepare":
            child.add_argument("--workers",type=int,default=8)
    a = parser.parse_args()
    if a.cmd=="plan":
        data = make_plan(a.repo,a.rep,a.root,a.previous)
        qs = data["targets"]
        info = dict(revision=REV,plan_sha256=digest(json_bytes(data)),test_people=len(qs),
                    donors=len(data["donors"]),late=sum(q["late"] for q in qs),early=sum(1-q["late"] for q in qs),
                    stable_reported=sum(q["stable"] for q in qs))
    else:
        plan = verified(a.plan,DOCS/"fr-stable-control-plan.json","plan_sha256")
        if a.cmd=="score":
            ledger = verified(a.ledger,DOCS/"fr-stable-control-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,ledger),sort_keys=True,indent=2))
            return
        data = prepare(a.repo,plan,a.cache,a.workers)
        rows = [r for g in data["targets"] for r in g["rows"]]
        info = dict(revision=REV,annex_revision=ANNEX_REV,plan_sha256=digest(json_bytes(plan)),
                    ledger_sha256=digest(json_bytes(data)),coverage=dict(Counter(r["status"] for r in rows)),
                    donor_coverage=dict(Counter(r["status"] for r in data["donors"])))
    a.output.write_bytes(json_bytes(data))
    print(json.dumps(info,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
