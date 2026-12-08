"""Blind two-choice identification of the third presentation of a word within one RepFR1 list."""
import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import Unusable, blob_index
from tools.fr_onset import ci, log_profile, verified
from tools.fr_order import digest, json_bytes
from tools.fr_order_neural import DOCS, table
from tools.fr_three import unit
from tools.fr_visible import comparison, credit, session_reader


REV = "25d6f8c3ca6fca57f411366cdcb573bad2a4478d"
ANNEX = "269949ef99b9cd41e2c4466bda2267fddb6907e2"
DATASET = "ds005411"
TASK = "RepFR1"
EVENTS = re.compile(r"sub-([^/]+)/ses-(\d+)/ieeg/sub-\1_ses-\2_task-RepFR1_events.tsv")
METHODS = ("combined","pre","post_to_pre","first","second","wave","wave_pre")


def study_blocks(repo, tree, path, person, session):
    grouped = defaultdict(list)
    ticks = []
    for row in csv.DictReader(io.StringIO(table(repo,tree,path)),delimiter="\t"):
        if row["trial_type"] != "WORD" or int(row["list"])<=0:
            continue
        if (row["subject"],int(row["session"]),row["experiment"]) != (person,session,TASK):
            raise ValueError("Event identity mismatch")
        grouped[int(row["list"])].append(row)
        if int(row["sample"])>=0:
            ticks.append((float(row["onset"]), int(row["sample"])))
    ordered = sorted(ticks)
    if any(t>u and j<=i for (u,i),(t,j) in zip(ordered,ordered[1:])):
        return {}
    blocks = {}
    for n,rows in grouped.items():
        rows.sort(key=lambda r:int(r["serialpos"]))
        if [int(r["serialpos"]) for r in rows] != list(range(27)):
            continue
        words = [r["item_name"].strip().upper() for r in rows]
        counts = Counter(words)
        if (sorted(counts.values()) != [1]*3+[2]*3+[3]*6 or "" in counts or "N/A" in counts
                or any(int(r["repeats"])!=counts[w] for w,r in zip(words,rows))
                or len({r["stim_file"] for r in rows})!=1):
            continue
        times = [float(r["onset"]) for r in rows]
        samples = [int(r["sample"]) for r in rows]
        if any(t<=u for u,t in zip(times,times[1:])) or min(samples)<0 or any(j<=i for i,j in zip(samples,samples[1:])):
            continue
        blocks[n] = dict(words=words,times=times,samples=samples,pool=rows[0]["stim_file"],
                         durations=[float(r["duration"]) for r in rows])
    return blocks


def candidates(person, session, n, block):
    words,times,durations = (block[k] for k in ("words","times","durations"))
    positions = defaultdict(list)
    for k,w in enumerate(words):
        positions[w].append(k)
    valid = {w:ks for w,ks in positions.items() if len(ks)==3
             and all(k>0 and durations[k]>=.525 and durations[k-1]>0
                     and times[k]-times[k-1]-durations[k-1]>=.475
                     and (k==26 or times[k+1]-times[k]>=.525) for k in ks)}
    for a,b in combinations(sorted(valid),2):
        i,j = valid[a],valid[b]
        if any(max(i[h],j[h])>=min(i[h+1],j[h+1]) for h in (0,1)):
            continue
        if max(abs(x-y) for x,y in zip(i,j))>6:
            continue
        if any(abs((i[h+1]-i[h])-(j[h+1]-j[h]))>5 for h in (0,1)):
            continue
        order = [([a,b] if i[h]<j[h] else [b,a]) for h in range(3)]
        key = digest(f"exo-repfr-word-1|{person}|{session}|{n}|{a}|{b}".encode())
        q = dict(session=session,list=n,slots=[sorted([x,y]) for x,y in zip(i,j)],
                 align=[order[1].index(w) for w in order[0]],answers=[order[0].index(w) for w in order[2]])
        direction = (order[0]==order[2],order[1]==order[2])
        yield key,(a,b),direction,q


def select(items):
    ordered = sorted(items,key=lambda entry:entry[0])
    by_cell = defaultdict(list)
    for entry in ordered:
        by_cell[entry[3]["session"],entry[2]].append(entry)
    used_lists, used_words, blocks = set(),set(),[]
    for _,words,(d1,d2),q in ordered:
        s,n = q["session"],q["list"]
        if (s,n) in used_lists or used_words.intersection(words):
            continue
        for _,other,_,r in by_cell[s,(not d1,not d2)]:
            m = r["list"]
            if n==m or (s,m) in used_lists or used_words.intersection(other) or set(words).intersection(other):
                continue
            blocks.append([q,r])
            used_lists.update(((s,n),(s,m)))
            used_words.update(words+other)
            break
        if len(blocks)==8:
            break
    return blocks


def make_plan(repo):
    tree = blob_index(repo,REV)
    people = defaultdict(list)
    for path in tree:
        m = EVENTS.fullmatch(path)
        if m:
            people[m[1]].append((int(m[2]),path))
    plan = {}
    for p,visits in sorted(people.items()):
        seen,items = set(),[]
        for s,path in sorted(visits):
            stem = path.removesuffix("_events.tsv")+"_acq-bipolar"
            if not all(stem+suffix in tree for suffix in ("_channels.tsv","_ieeg.edf","_ieeg.json")):
                continue
            for n,block in sorted(study_blocks(repo,tree,path,p,s).items()):
                seq = tuple(block["words"])
                if seq not in seen:
                    items.extend(candidates(p,s,n,block))
                    seen.add(seq)
        chosen = select(items)
        if chosen:
            plan[p] = chosen
    return plan,dict(people_screened=len(people),sessions_screened=sum(map(len,people.values())))


def wave_profile(x, rate):
    edges = [round(i*.01*rate) for i in range(41)]
    edges[-1] = x.shape[-1]
    means = np.add.reduceat(x.astype(float),edges[:-1],axis=-1)/np.diff(edges)
    return (means-x.mean(axis=-1,keepdims=True))/np.maximum(1.,x.std(axis=-1,keepdims=True))


def similarities(features, align):
    # Stages are (presentation, chronological word, phase, electrode, feature).
    vec = np.array([[[unit(x-x.mean()) for x in pair] for pair in stage] for stage in features])
    first, second, query = vec
    second = second[align]
    merged = np.array([[unit(a+b) for a,b in zip(one,two)] for one,two in zip(first,second)])
    def matrix(t,ref):
        scores = np.sum(t[:,None,:]*ref[None,:,:],axis=-1)
        if not np.isfinite(scores).all() or (np.abs(scores)>1+1e-10).any():
            raise ValueError("Invalid cosine score")
        return scores.round(12).tolist()
    return dict(combined=matrix(query[:,1],merged[:,1]),pre=matrix(query[:,0],merged[:,0]),
                post_to_pre=matrix(query[:,0],merged[:,1]),first=matrix(query[:,1],first[:,1]),
                second=matrix(query[:,1],second[:,1]))


def predict(reader, rate, block, slots, align):
    times,samples = np.asarray(block["times"]),np.asarray(block["samples"])
    if np.max(abs((samples-samples[0])/rate-(times-times[0])))>.1:
        raise Unusable("list_sample_clock")
    width = round(.4*rate)
    pre,post = round(-.45*rate),round(.1*rate)
    waves = []
    for pair in slots:
        two = []
        for k in pair:
            anchor = int(samples[k])
            two.append(reader.windows(anchor+pre,anchor+post,width))
        waves.append(two)
    raw = np.array(waves)
    clipped = ((raw<=reader.low[:,None])|(raw>=reader.high[:,None])).mean(axis=-1)
    good = ((clipped<=.01)&(raw.max(axis=-1)>raw.min(axis=-1))).all(axis=(0,1,2))
    if good.sum()<4:
        raise Unusable("insufficient_good_electrodes")
    raw = raw[:,:,:,good,:]
    spectral = similarities(log_profile(raw,rate),align)
    wave = similarities(wave_profile(raw,rate),align)
    return dict(**spectral,wave=wave["combined"],wave_pre=wave["pre"],channels=int(good.sum()))


def prepare(repo, plan, cache, workers):
    tree = blob_index(repo,REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX).items() if k.endswith(".edf.log.rmet")}
    def run(person):
        readers,blocks,results = {},{},[]
        for group in plan[person]:
            session = group[0]["session"]
            try:
                if session not in readers:
                    reader,rate,_ = session_reader(repo,tree,versions,cache,person,session,task=TASK,dataset=DATASET)
                    readers[session] = reader,rate
                    path = f"sub-{person}/ses-{session}/ieeg/sub-{person}_ses-{session}_task-RepFR1_events.tsv"
                    blocks[session] = study_blocks(repo,tree,path,person,session)
                reader,rate = readers[session]
                values = [predict(reader,rate,blocks[session][q["list"]],q["slots"],q["align"]) for q in group]
                results.append(dict(status="usable",values=values))
            except Unusable as err:
                results.append(dict(status=str(err)))
        receipts = {str(s):dict(parts=r.source.parts,spec=r.source.spec) for s,(r,_) in readers.items()}
        return dict(person=person,groups=results,receipts=receipts)
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run,sorted(plan)))


def evaluate(plan, ledger):
    by_person = defaultdict(list)
    totals = Counter()
    all_queries = 0
    for row in ledger:
        sums = Counter()
        n = 0
        for qset,out in zip(plan[row["person"]],row["groups"]):
            if out["status"]!="usable":
                continue
            for q,val in zip(qset,out["values"]):
                for m in METHODS:
                    sums[m] += 2*credit(val[m],q["answers"])[0]
                n+=2
        if n:
            for m in METHODS:
                by_person[m].append(sums[m]/n)
            totals.update(sums)
            all_queries += n
    n = len(by_person["combined"])
    if not n:
        return dict(people=0,queries=0,gate=False)
    summary = {m:dict(mean=float(np.mean(x)),interval=ci(x),credit=float(totals[m])) for m,x in by_person.items()}
    checks = {}
    for m,base in [("chance",.5),("pre",by_person["pre"])]:
        delta = np.array(by_person["combined"]) - base
        checks[m] = dict(**comparison(delta.tolist()),interval=ci(delta))
    return dict(people=n,queries=all_queries,methods=summary,comparisons=checks,
                gate=n>=20 and all(c["difference"]>0 and c["p"]<=.05 for c in checks.values()))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd",required=True)
    for command,names in [("plan",("repo","output")),("prepare",("repo","plan","cache","output")),
                          ("score",("plan","ledger"))]:
        args = sub.add_parser(command)
        for name in names:
            args.add_argument(name,type=Path)
        if command=="prepare":
            args.add_argument("--workers",type=int,default=8)
    args = p.parse_args()
    if args.cmd=="plan":
        result,info = make_plan(args.repo)
        groups = sum(len(v) for v in result.values())
        info.update(revision=REV,people=len(result),groups=groups,queries=4*groups,plan_sha256=digest(json_bytes(result)))
    else:
        plan = verified(args.plan,DOCS/"repfr-word-plan.json","plan_sha256")
        if args.cmd=="score":
            rows = verified(args.ledger,DOCS/"repfr-word-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,rows),indent=2,sort_keys=True))
            return
        result = prepare(args.repo,plan,args.cache,args.workers)
        counts = Counter(b["status"] for row in result for b in row["groups"])
        spans = {(r["spec"]["annex"],part) for row in result for r in row["receipts"].values() for part in r["parts"]}
        info = dict(revision=REV,annex_revision=ANNEX,plan_sha256=digest(json_bytes(plan)),group_outcomes=dict(counts),
                    range_count=len(spans),range_bytes=sum(int(b)-int(a)+1 for _,part in spans for a,b in [part.split("-")]),
                    ledger_sha256=digest(json_bytes(result)))
    args.output.write_bytes(json_bytes(result))
    print(json.dumps(info,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
