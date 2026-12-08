"""Pre-speech animal versus tool classification in position-matched catFR1 lists."""
import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import Unusable, blob_index
from tools.fr_onset import ci, classify, log_profile, verified
from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_same_word_report import pooled
from tools.fr_visible import comparison, prefix, session_reader, win

REV = "2af9e88db8d4517883dd71733b5be654aa80f088"
ANNEX = "b34853fa0a1043d67d4397c34e0df946034539d4"
TABLE = re.compile(r"sub-([^/]+)/ses-(\d+)/ieeg/sub-\1_ses-\2_task-catFR1_events.tsv")
ANIMAL = {"FARMANIMALS","BIRDS","OCEANANIMALS","ZOO","INSECTS"}
TOOL = {"TOOLS","KITCHENTOOLS"}


def rank(*args):
    return digest(json_bytes(["exo-catfr-first-category-v1",*args]))


def trial(rows,p,s,n,rate,lexicon):
    if any((r["subject"],int(r["session"]),r["experiment"])!=(p,s,"catFR1") for r in rows):
        raise ValueError("Event identity mismatch")
    study = sorted((r for r in rows if r["trial_type"]=="WORD"),key=lambda r:int(r["serialpos"]))
    if [int(r["serialpos"]) for r in study]!=list(range(1,13)) or any(
            Path(r["stim_file"]).name!="wordpool_categorized_EN.txt" for r in study):
        return
    words = [r["item_name"].strip().upper() for r in study]
    cats = [r["category"].upper() for r in study]
    if len(set(words))!=12 or sorted(Counter(cats).values())!=[4,4,4] or any(
            w not in lexicon.get(c,[]) for w,c in zip(words,cats)):
        return
    layout = "".join("A" if c in ANIMAL else "T" if c in TOOL else "X" for c in cats)
    if any(layout.count(c)!=4 for c in "ATX"):
        return
    starts = [r for r in rows if r["trial_type"]=="REC_START"]
    ends = [r for r in rows if r["trial_type"]=="REC_END"]
    voices = sorted((r for r in rows if r["trial_type"].startswith("REC_WORD")),key=lambda r:float(r["onset"]))
    if len(starts)!=1 or len(ends)!=1 or not voices:
        return
    start,end=starts[0],ends[0]
    v=voices[0]
    if v["trial_type"]!="REC_WORD" or (len(voices)>1 and float(v["onset"])==float(voices[1]["onset"])):
        return
    spoken = v["item_name"].strip().upper()
    if spoken not in words:
        return
    k = words.index(spoken)
    if v["category"].upper()!=cats[k] or layout[k]=="X":
        return
    times = [float(r["onset"]) for r in study]
    t0,t1,onset = (float(r["onset"]) for r in (start,end,v))
    if any(b<=a for a,b in zip(times,times[1:])) or times[-1]+float(study[-1]["duration"])>t0 or not (
            t0<onset<=float(voices[-1]["onset"])<=t1):
        return
    delay = onset-t0
    if delay<1.5 or abs(float(v["response_time"])-delay)>.1:
        return
    first = int(study[0]["sample"])
    if any(int(r["sample"])<0 or abs((int(r["sample"])-first)/rate-(float(r["onset"])-times[0]))>.1
           for r in [*study,start,v,end]):
        return
    return dict(person=p,session=s,list=n,layout=layout,words=words,spoken=spoken,tool=int(layout[k]=="T"),
                sample=int(v["sample"]),delay=round(delay,6))


def key(q):
    return (q["person"],q["session"],q["list"])


def match(candidates):
    by_layout=defaultdict(lambda:[[],[]])
    for q in candidates:
        by_layout[q["layout"]][q["tool"]].append(q)
    edges=[]
    for animal,tool in by_layout.values():
        for a in animal:
            for t in tool:
                if a["person"]!=t["person"] and abs(a["delay"]-t["delay"])<=1.:
                    pair=sorted((a,t),key=key)
                    edges.append((rank("pair",*[key(q) for q in pair]),pair))
    used,held=set(),[]
    for _,pair in sorted(edges,key=lambda edge:edge[0]):
        people={q["person"] for q in pair}
        if used.isdisjoint(people):
            held.append(pair)
            used.update(people)
    return held


def make_plan(repo,earlier,control):
    old=verified(earlier,DOCS/"fr-same-word-report-plan.json","plan_sha256")
    new=verified(control,DOCS/"fr-stable-control-plan.json","plan_sha256")
    previous=set(old["donors"]) | {q["person"] for plan in (old,new) for q in plan["targets"]}
    tree=blob_index(repo,REV)
    lex=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    by_person=defaultdict(list)
    screened=set()
    for path,blob in tree.items():
        m=TABLE.fullmatch(path)
        if not m:
            continue
        p,s=m[1],int(m[2])
        stem=prefix(p,s,"catFR1")+"_acq-bipolar"
        if not all(stem+end in tree for end in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
            continue
        screened.add(p)
        rate=float(json.loads(git(repo,"cat-file","blob",tree[stem+"_ieeg.json"]))["SamplingFrequency"])
        rows=csv.DictReader(io.StringIO(git(repo,"cat-file","blob",blob).decode("utf-8-sig")),delimiter="\t")
        lists=defaultdict(list)
        for r in rows:
            if int(r["list"])>0:
                lists[int(r["list"])].append(r)
        ticks=sorted((float(r["onset"]),int(r["sample"])) for rs in lists.values() for r in rs
                     if r["trial_type"]=="WORD" and int(r["sample"])>=0)
        if any(y>x and j<=i for (x,i),(y,j) in zip(ticks,ticks[1:])):
            continue
        for n,rs in lists.items():
            q=trial(rs,p,s,n,rate,lex)
            if q:
                by_person[p].append(q)
    # Historical subjects go to development; half of the other IDs are reserved by hash for testing.
    donors={}
    candidates=[]
    for p,qs in sorted(by_person.items()):
        if p not in previous and int(rank("split",p)[:8],16)%2==1:
            candidates.extend(qs)
            continue
        cells=[[q for q in qs if q["tool"]==k] for k in (0,1)]
        if all(cells):
            donors[p]=[min(group,key=lambda q:rank("train",key(q))) for group in cells]
    pairs=match(candidates)
    data=dict(donors=donors,pairs=pairs)
    info=dict(revision=REV,screened_people=len(screened),eligible_lists=sum(map(len,by_person.values())),
              eligible_people=len(by_person),training_people=len(donors),test_candidate_lists=len(candidates),
              test_candidate_people=len({q["person"] for q in candidates}),test_pairs=len(pairs),test_people=2*len(pairs),
              plan_sha256=digest(json_bytes(data)))
    return data,info


def prepare(repo,plan,cache,workers):
    tree=blob_index(repo,REV)
    versions={k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX).items() if k.endswith(".edf.log.rmet")}
    questions=sorted([q for qs in plan["donors"].values() for q in qs]+[q for pair in plan["pairs"] for q in pair],key=key)
    visits=defaultdict(list)
    for q in questions:
        visits[q["person"],q["session"]].append((q["list"],q["sample"]))
    def read_visit(item):
        (p,s),locations=item
        reader=None
        rows=[]
        try:
            reader,fs,_=session_reader(repo,tree,versions,cache,p,s,task="catFR1",dataset="ds004809")
            for n,sample in locations:
                row=dict(person=p,session=s,list=n)
                try:
                    x=np.stack(reader.windows(sample-round(1.25*fs),sample-round(.75*fs),round(.5*fs)))
                    clip=((x<=reader.low[:,None]) | (x>=reader.high[:,None])).mean(-1)
                    good=((x.max(-1)>x.min(-1)) & (clip<=.01)).all(axis=0)
                    if good.sum()<4:
                        raise Unusable("insufficient_good_electrodes")
                    row.update(status="usable",channels=int(good.sum()),features=pooled(log_profile(x[:,good,:],fs)).tolist())
                except Unusable as err:
                    row["status"]=str(err)
                rows.append(row)
        except Unusable as err:
            rows=[dict(person=p,session=s,list=n,status=str(err)) for n,_ in locations]
        result=dict(rows=rows)
        if reader is not None:
            result["receipt"]=dict(spec=reader.source.spec,parts=reader.source.parts)
        return result
    with ThreadPoolExecutor(workers) as pool:
        records=list(pool.map(read_visit,sorted(visits.items())))
    bank={key(row):row for record in records for row in record["rows"]}
    if len(bank)!=len(questions):
        raise ValueError("Feature ledger coverage mismatch")
    predictions=[]
    for pair in plan["pairs"]:
        stimuli={w for q in pair for w in q["words"]}
        training=[qs for qs in plan["donors"].values() if all(q["spoken"] not in stimuli and
                  bank[key(q)]["status"]=="usable" for q in qs)]
        row=dict(donors=len(training))
        if not all(bank[key(q)]["status"]=="usable" for q in pair):
            row["status"]="unusable_test_window"
        elif len(training)<4:
            row["status"]="insufficient_training_people"
        else:
            x=np.array([[bank[key(q)]["features"] for q in qs] for qs in training])
            y=np.array([bank[key(q)]["features"] for q in pair])
            times=np.log1p([[q["delay"] for q in qs] for qs in training])[:,:,None,None]
            delays=np.log1p([q["delay"] for q in pair])[:,None,None]
            scores=np.column_stack((classify(x[:,:,1],y[:,1]),classify(x[:,:,0],y[:,0]),classify(times,delays)))
            if not np.isfinite(scores).all():
                raise ValueError("Nonfinite scores")
            row.update(status="usable",scores=scores.tolist())
        predictions.append(row)
    return dict(records=records,predictions=predictions)


def evaluate(plan,ledger):
    if len(plan["pairs"])!=len(ledger["predictions"]):
        raise ValueError("Missing dyads")
    groups=defaultdict(list)
    for pair,row in zip(plan["pairs"],ledger["predictions"]):
        if row["status"]!="usable":
            continue
        labels=[q["tool"] for q in pair]
        if sorted(labels)!=[0,1] or pair[0]["layout"]!=pair[1]["layout"]:
            raise ValueError("Invalid paired question")
        x=np.asarray(row["scores"])
        if x.shape!=(2,3) or not np.isfinite(x).all():
            raise ValueError("Invalid dyad scores")
        animal,tool=labels.index(0),labels.index(1)
        for i,name in enumerate(("late","early","latency")):
            groups[name].append(win(x[tool,i]-x[animal,i]))
        groups["individual_late"].append((win(x[tool,0])+win(-x[animal,0]))/2)
    if not groups:
        return dict(dyads=0,people=0,gate=False)
    n=len(groups["late"])
    methods={}
    for k,v in groups.items():
        scale=2 if k=="individual_late" else 1
        methods[k]=dict(credit=sum(v)*scale,decisions=n*scale,mean=float(np.mean(v)),interval=ci(v))
    late=np.asarray(groups["late"])
    tests={k:comparison(d.tolist()) for k,d in (("chance",late-.5),("early",late-groups["early"]),("latency",late-groups["latency"]))}
    return dict(dyads=n,people=2*n,methods=methods,comparisons=tests,
                gate=n>=20 and all(t["difference"]>0 and t["p"]<=.05 for t in tests.values()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","previous","control","output")),("prepare",("repo","plan","cache","output")),
                      ("score",("plan","ledger"))):
        child=sub.add_parser(cmd)
        for name in names:
            child.add_argument(name,type=Path)
        if cmd=="prepare":
            child.add_argument("--workers",type=int,default=8)
    a=parser.parse_args()
    if a.cmd=="plan":
        data,info=make_plan(a.repo,a.previous,a.control)
    else:
        plan=verified(a.plan,DOCS/"catfr-first-category-plan.json","plan_sha256")
        if a.cmd=="score":
            ledger=verified(a.ledger,DOCS/"catfr-first-category-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,ledger),sort_keys=True,indent=2))
            return
        data=prepare(a.repo,plan,a.cache,a.workers)
        info=dict(revision=REV,annex_revision=ANNEX,plan_sha256=digest(json_bytes(plan)),ledger_sha256=digest(json_bytes(data)),
                  coverage=dict(Counter(r["status"] for r in data["predictions"])))
    a.output.write_bytes(json_bytes(data))
    print(json.dumps(info,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
