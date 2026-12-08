"""Compare 10-ms waveform bins and five-band templates for held-session word identity."""
import argparse
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import ANNEX_REV, Unusable, blob_index
from tools.fr_onset import ci, durations_for, exclude_prior, new_visits, verified
from tools.fr_order import REV, digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_visible import (comparison, credit, question, select_balanced, session_reader, study_lists,
                              unique_occurrences)
from tools.fr_within_order import repeated_sources
from tools.pal_report import power_change


def make_plan(repo, root, onset):
    sources = repeated_sources(repo)
    omit = exclude_prior(root,sources)
    for p,q in onset.items():
        for s,slots in zip(q["sessions"],q["slots"]):
            omit[p][s].update(n for n,_ in slots)
    plan = {}
    for p,sessions in sorted(sources.items()):
        clean = new_visits(repo,p,sessions,omit[p])
        maps = []
        for s,blocks in sorted(clean.items()):
            length = durations_for(repo,sessions[s])
            unique = unique_occurrences(blocks,set(),set())
            maps.append({w:loc for w,loc in unique.items() if length[loc[0]][loc[1]] >= .625})
        if len(maps)==2:
            items = select_balanced(p,*maps)
            if items:
                plan[p] = dict(sessions=sorted(clean),items=items)
    return plan


def time_bins(base, target, rate):
    width = target.shape[-1]
    edges = np.array([round(i*.01*rate) for i in range(51)])
    edges[-1] = width
    if not np.all(np.diff(edges)>0):
        raise ValueError("Insufficient temporal resolution for 10-ms bins")
    v = target.astype(float)
    means = np.add.reduceat(v,edges[:-1],axis=-1)/np.diff(edges)
    return (means-base.mean(axis=-1,keepdims=True))/np.maximum(base.std(axis=-1,keepdims=True),1.)


def features(reader, blocks, slots, held):
    epoch, rate, ids = reader
    good = np.ones(len(epoch.labels),dtype=bool)
    bank = {"wave":[[],[]],"band":[[],[]]}
    for n,k in slots:
        samples = np.array(blocks[n]["samples"])
        times = np.array(blocks[n]["times"])
        if samples.min()<0 or np.max(abs((samples-samples[0])/rate-(times-times[0])))>.1:
            raise Unusable("list_sample_clock")
        anchor = int(samples[k-1])
        for j,(a,b) in enumerate([(-.65,.1)]+([(-1.25,-.75)] if held else [])):
            base, probe = epoch.windows(anchor+round(a*rate),anchor+round(b*rate),round(.5*rate))
            for raw in (base,probe):
                sat = ((raw<=epoch.low[:,None]) | (raw>=epoch.high[:,None])).mean(axis=1)
                good &= (raw.max(axis=1)>raw.min(axis=1)) & (sat<=.01)
            bank["wave"][j].append(time_bins(base,probe,rate))
            bank["band"][j].append(power_change(base.astype(float),probe.astype(float),rate))
    index = {ids[ch]:i for i,ch in enumerate(epoch.labels) if good[i]}
    return {k:(index,np.array(post),np.array(pre)) for k,(post,pre) in bank.items()}


def prepare(repo, plan, cache, workers):
    sources = repeated_sources(repo)
    tree = blob_index(repo,REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX_REV).items() if k.endswith(".edf.log.rmet")}
    def run(p):
        q = plan[p]
        readers, lists = [], []
        row = {"person":p}
        try:
            for s in q["sessions"]:
                blocks, reset = study_lists(repo,p,s,sources[p][s])
                if reset:
                    raise Unusable("presentation_clock_reset")
                readers.append(session_reader(repo,tree,versions,cache,p,s))
                lists.append(blocks)
            values = []
            for item in q["items"]:
                a,b = [features(readers[j],lists[j],item[key],bool(j))
                       for j,key in enumerate(("source","query"))]
                values.append({k:question(a[k],b[k]) for k in a})
            row.update(status="usable",values=values)
        except Unusable as err:
            row["status"] = str(err)
        row["receipts"] = [dict(spec=e.source.spec,parts=e.source.parts) for e,_,_ in readers]
        return row
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run,sorted(plan)))


def evaluate(plan, ledger):
    series = {k:[] for k in ("wave","wave_pre","band","band_pre")}
    for row in ledger:
        if row["status"]!="usable":
            continue
        for key,values in series.items():
            method = key.split("_")[0]
            phase = "pre" if key.endswith("_pre") else "post"
            questions = plan[row["person"]]["items"]
            values.append(float(np.mean([credit(v[method][phase],q["answers"])[0]
                                         for v,q in zip(row["values"],questions)])))
    v = {k:np.asarray(x) for k,x in series.items()}
    n = len(v["wave"])
    if not n:
        return dict(people=0,gate=False)
    comparisons = {}
    for key, baseline in [("chance",.5),("pre",v["wave_pre"]),("band",v["band"])]:
        delta = v["wave"] - baseline
        comparisons[key] = dict(**comparison(delta.tolist()),interval=ci(delta))
    return dict(people=n,queries=4*n,
                methods={k:dict(credit=float(x.sum()*4),mean=float(np.mean(x)),interval=ci(x)) for k,x in v.items()},
                comparisons=comparisons,
                gate=n>=20 and all(x["difference"]>0 and x["p"]<=.05 for x in comparisons.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd",required=True)
    p = sub.add_parser("plan")
    for k in ("repo","previous_root","onset_plan","output"):
        p.add_argument(k,type=Path)
    p = sub.add_parser("prepare")
    for k in ("repo","plan","cache","output"):
        p.add_argument(k,type=Path)
    p.add_argument("--workers",type=int,default=8)
    p = sub.add_parser("score")
    for k in ("plan","ledger"):
        p.add_argument(k,type=Path)
    args = parser.parse_args()
    if args.cmd=="plan":
        onset = verified(args.onset_plan,DOCS/"fr-onset-plan.json","plan_sha256")
        result = make_plan(args.repo,args.previous_root,onset)
        info = dict(revision=REV,people=len(result),plan_sha256=digest(json_bytes(result)))
    else:
        plan = verified(args.plan,DOCS/"fr-wave-word-plan.json","plan_sha256")
        if args.cmd=="score":
            rows = verified(args.ledger,DOCS/"fr-wave-word-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,rows),indent=2,sort_keys=True))
            return
        if not json.loads((DOCS/"fr-onset-result.json").read_bytes())["gate"]:
            raise ValueError("The prespecified onset control did not pass")
        result = prepare(args.repo,plan,args.cache,args.workers)
        info = dict(revision=REV,annex_revision=ANNEX_REV,ledger_sha256=digest(json_bytes(result)),
                    coverage=dict(Counter(row["status"] for row in result)))
    args.output.write_bytes(json_bytes(result))
    print(json.dumps(info,indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
