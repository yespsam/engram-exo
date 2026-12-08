"""Classify a displayed catFR1 word with globally held-out people and word identities."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from tools.catfr_first_category import ANIMAL, ANNEX, REV, TABLE, TOOL
from tools.fr_neural_wave import Unusable, blob_index
from tools.fr_onset import ci, verified
from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_same_word_report import pooled
from tools.fr_visible import comparison, prefix, session_reader, win
from tools.repfr_report import clean_window
from tools.repfr_state import decisions, features


def rank(*fields):
    return digest(json_bytes(["exo-catfr-visible-category-v1",*fields]))


def word_split(lexicon):
    sides = {}
    for category in sorted(ANIMAL | TOOL):
        words = sorted(lexicon[category],key=lambda w:rank("word",category,w))
        if len(words)!=len(set(words)) or sides.keys() & set(words):
            raise ValueError("Ambiguous category dictionary")
        for i,w in enumerate(words):
            sides[w] = "train" if i<len(words)//2 else "test"
    return sides


def study_blocks(repo,blob,p,s,lexicon,*,task="catFR1",pool="wordpool_categorized_EN.txt"):
    by_list = defaultdict(list)
    rows = csv.DictReader(io.StringIO(git(repo,"cat-file","blob",blob).decode("utf-8-sig")),delimiter="\t")
    for r in rows:
        n=int(r["list"])
        if n<=0 or r["trial_type"]!="WORD":
            continue
        if (r["subject"],int(r["session"]),r["experiment"])!=(p,s,task):
            raise ValueError("Study event identity mismatch")
        by_list[n].append(r)
    clock=sorted((float(r["onset"]),int(r["sample"])) for rs in by_list.values() for r in rs if int(r["sample"])>=0)
    if any(y>x and j<=i for (x,i),(y,j) in zip(clock,clock[1:])):
        return {}
    blocks={}
    for n,rs in by_list.items():
        rs.sort(key=lambda r:int(r["serialpos"]))
        if [int(r["serialpos"]) for r in rs]!=list(range(1,13)) or any(
                Path(r["stim_file"]).name!=pool for r in rs):
            continue
        words=[r["item_name"].strip().upper() for r in rs]
        cats=[r["category"].upper() for r in rs]
        times=[float(r["onset"]) for r in rs]
        samples=[int(r["sample"]) for r in rs]
        if (len(set(words))!=12 or sorted(Counter(cats).values())!=[4,4,4] or min(samples)<0
                or any(a>=b for a,b in zip(times,times[1:])) or any(w not in lexicon.get(c,[]) for w,c in zip(words,cats))):
            continue
        blocks[n]=dict(words=words,categories=cats,times=times,samples=samples,durations=[float(r["duration"]) for r in rs])
    return blocks


def visit_options(blocks,p,s,side,split,skip,fs):
    cells=defaultdict(lambda:[[],[]])
    for n,b in blocks.items():
        if n in skip:
            continue
        times,samples=b["times"],b["samples"]
        if max(abs((j-samples[0])/fs-(t-times[0])) for j,t in zip(samples,times))>.1:
            continue
        for k,(w,c) in enumerate(zip(b["words"],b["categories"])):
            if c not in ANIMAL|TOOL or split.get(w)!=side or not clean_window(b,k) or b["categories"][k-1] in ANIMAL|TOOL:
                continue
            cells[k,len(w),b["durations"][k]][int(c in TOOL)].append((n,w,times[k]))
    best={}
    for (k,_,_), (animals,tools) in cells.items():
        for a,aw,at in animals:
            for b,bw,bt in tools:
                if a==b or at==bt or blocks[a]["words"]==blocks[b]["words"]:
                    continue
                order=int(bt>at)
                h=rank("question",p,s,a,b,k)
                if order in best and best[order][0]<=h:
                    continue
                pair=sorted([(a,k,aw),(b,k,bw)])
                best[order]=(h,dict(person=p,session=s,slots=[[n,j] for n,j,_ in pair],
                                    words=[w for _,_,w in pair],tool=next(i for i,v in enumerate(pair) if v[0]==b),
                                    tool_later=order))
    return best


def balanced(options):
    fixed=[[p for p,v in options.items() if set(v)=={d}] for d in (0,1)]
    both=sorted((p for p,v in options.items() if len(v)==2),key=lambda p:rank("person",p))
    half=min(len(options)//2,*(len(v)+len(both) for v in fixed))
    records=[]
    for d,people in enumerate(fixed):
        people=sorted(people,key=lambda p:rank("person",p))[:half]
        need=half-len(people)
        selected=people+both[:need]
        both=both[need:]
        records.extend(options[p][d][1] for p in selected)
    return sorted(records,key=lambda q:q["person"])


def make_plan(repo,root):
    recall=verified(root/"catfr-first-category/plan.json",DOCS/"catfr-first-category-plan.json","plan_sha256")
    previous=verified(root/"fr-same-word-report/plan.json",DOCS/"fr-same-word-report-plan.json","plan_sha256")
    stable=verified(root/"fr-stable-control/plan.json",DOCS/"fr-stable-control-plan.json","plan_sha256")
    used=[q for qs in recall["donors"].values() for q in qs]+[q for pair in recall["pairs"] for q in pair]
    omit=defaultdict(set)
    for q in used:
        omit[q["person"],q["session"]].add(q["list"])
    old=set(previous["donors"]) | {q["person"] for plan in (previous,stable) for q in plan["targets"]} | {q["person"] for q in used}
    tree=blob_index(repo,REV)
    lex=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    split=word_split(lex)
    options={side:defaultdict(dict) for side in ("train","test")}
    for path,blob in tree.items():
        m=TABLE.fullmatch(path)
        if not m:
            continue
        p,s=m[1],int(m[2])
        stem=prefix(p,s,"catFR1")+"_acq-bipolar"
        if not all(stem+end in tree for end in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
            continue
        side="train" if p in old or int(rank("split",p)[:8],16)%3==0 else "test"
        blocks=study_blocks(repo,blob,p,s,lex)
        fs=float(json.loads(git(repo,"cat-file","blob",tree[stem+"_ieeg.json"]))["SamplingFrequency"])
        opts=visit_options(blocks,p,s,side,split,omit[p,s],fs)
        for d,opt in opts.items():
            current=options[side][p]
            if d not in current or current[d][0]>opt[0]:
                current[d]=opt
    plan={side:balanced(v) for side,v in options.items()}
    info=dict(revision=REV,plan_sha256=digest(json_bytes(plan)))
    for side,rows in plan.items():
        words=[{q["words"][q["tool"] if c else 1-q["tool"]] for q in rows} for c in (0,1)]
        info[side]=dict(eligible_people=len(options[side]),people=len(rows),animal_words=len(words[0]),tool_words=len(words[1]),
                        tool_later=sum(q["tool_later"] for q in rows))
    return plan,info


def prepare(repo,plan,cache,workers):
    tree=blob_index(repo,REV)
    versions={k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX).items() if k.endswith(".edf.log.rmet")}
    lex=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    def extract(item):
        p,s,coords=item
        row=dict(person=p,session=s)
        e=None
        try:
            e,fs,_=session_reader(repo,tree,versions,cache,p,s,task="catFR1",dataset="ds004809")
            blocks=study_blocks(repo,tree[prefix(p,s,"catFR1")+"_events.tsv"],p,s,lex)
            x,good=features(e,fs,blocks,coords)
            if good.sum()<4:
                raise Unusable("insufficient_good_electrodes")
            row.update(status="usable",channels=int(good.sum()),features=pooled(x[:,:,good,:]).tolist())
        except Unusable as err:
            row["status"]=str(err)
        if e is not None:
            row["receipt"]=dict(spec=e.source.spec,parts=e.source.parts)
        return row
    records={}
    with ThreadPoolExecutor(workers) as pool:
        for side,questions in plan.items():
            records[side]=list(pool.map(extract,[(q["person"],q["session"],q["slots"]) for q in questions]))
    fit=[]
    for q,r in zip(plan["train"],records["train"]):
        if r["status"]=="usable":
            x=np.asarray(r["features"])
            fit.append(x[[1-q["tool"],q["tool"]]])
    for row in records["test"]:
        if row["status"]=="usable":
            if len(fit)<10:
                row["status"]="insufficient_training_people"
            else:
                row["scores"]=decisions(np.stack(fit),np.asarray(row["features"])).tolist()
    return records


def evaluate(plan,ledger):
    values=defaultdict(list)
    direction=defaultdict(list)
    for side,qs in plan.items():
        if [q["person"] for q in qs]!=[r["person"] for r in ledger[side]]:
            raise ValueError("Ledger identity or coverage mismatch")
    for q,r in zip(plan["test"],ledger["test"]):
        if r["status"]!="usable":
            continue
        x=np.asarray(r["scores"])
        if x.shape!=(2,4) or not np.isfinite(x).all():
            raise ValueError("Invalid predictions")
        t=q["tool"]
        for col,name in enumerate(("post","pre")):
            a,b=win(-x[1-t,col]),win(x[t,col])
            values[name].append((a+b)/2)
            values["paired_"+name].append(win(x[t,col]-x[1-t,col]))
            if col==0:
                values["animal"].append(a)
                values["tool"].append(b)
                direction[q["tool_later"]].append(values["paired_post"][-1])
        values["onset"].append(sum(win(-a)+win(b) for a,b in x[:,2:])/4)
    n=len(values["post"])
    if not n:
        return dict(people=0,gate=False)
    methods={}
    for k,v in values.items():
        scale={"post":2,"pre":2,"onset":4}.get(k,1)
        methods[k]=dict(credit=sum(v)*scale,decisions=n*scale,mean=float(np.mean(v)),interval=ci(v))
    post=np.asarray(values["post"])
    comparisons={k:dict(**comparison(delta.tolist()),interval=ci(delta)) for k,delta in (
        ("chance",post-.5),("pre",post-values["pre"]),("paired_chance",np.asarray(values["paired_post"])-.5))}
    return dict(people=n,training_people=sum(r["status"]=="usable" for r in ledger["train"]),
                methods=methods,comparisons=comparisons,paired_by_tool_timing={
                    str(k):dict(people=len(v),credit=sum(v)) for k,v in direction.items()},
                gate=n>=20 and all(c["difference"]>0 and c["p"]<=.05 for c in comparisons.values()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","root","output")),("prepare",("repo","plan","cache","output")),
                      ("score",("plan","ledger"))):
        child=sub.add_parser(cmd)
        for name in names:
            child.add_argument(name,type=Path)
        if cmd=="prepare":
            child.add_argument("--workers",type=int,default=8)
    a=parser.parse_args()
    if a.cmd=="plan":
        data,info=make_plan(a.repo,a.root)
    else:
        plan=verified(a.plan,DOCS/"catfr-visible-category-plan.json","plan_sha256")
        if a.cmd=="score":
            ledger=verified(a.ledger,DOCS/"catfr-visible-category-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,ledger),sort_keys=True,indent=2))
            return
        data=prepare(a.repo,plan,a.cache,a.workers)
        info=dict(revision=REV,annex_revision=ANNEX,plan_sha256=digest(json_bytes(plan)),ledger_sha256=digest(json_bytes(data)),
                  coverage={side:dict(Counter(r["status"] for r in rows)) for side,rows in data.items()})
    a.output.write_bytes(json_bytes(data))
    print(json.dumps(info,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
