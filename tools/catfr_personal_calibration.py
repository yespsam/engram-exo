"""Use earlier reference words to adjust a frozen visual-category threshold."""
import argparse
import csv
import io
import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np

from tools.catfr_first_category import ANIMAL, ANNEX, REV, TOOL
from tools.catfr_visible_category import study_blocks, word_split
from tools.fr_neural_wave import Unusable, blob_index
from tools.fr_onset import ci, verified
from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_same_word_report import pooled
from tools.fr_visible import comparison, prefix, session_reader, win
from tools.repfr_report import clean_window
from tools.repfr_state import decisions, features


# Independent releases of the same categorized word-list task family.
SOURCES = {
    "catFR1": ("ds004809",REV,ANNEX,"wordpool_categorized_EN.txt"),
    "catFR2": ("ds005491","9020ba1cb794206461b515d3cbe593d826cc122e","e83bf323c0149aa487213fd6959fc1b461e83b2a","wordpool_categorized_EN.txt"),
    "catFR3": ("ds005558","5224509a4360d3de022326982b99bf4236ab644b","bd95c510100a870a588ffe3a3b76bb75011b2356","wordpool.txt"),
}


def repo_path(root,task):
    folder="catfr-first-category" if task=="catFR1" else "catfr-personal-calibration"
    return root/folder/SOURCES[task][0]


def previous_plan(root,folder,lock):
    return verified(root/folder/"plan.json",DOCS/(lock+"-plan.json"),"plan_sha256")


def previous_people(root):
    prior=previous_plan(root,"fr-same-word-report","fr-same-word-report")
    stable=previous_plan(root,"fr-stable-control","fr-stable-control")
    recall=previous_plan(root,"catfr-first-category","catfr-first-category")
    visual=previous_plan(root,"catfr-visible-category","catfr-visible-category")
    return (set(prior["donors"]) | set(recall["donors"]) | {q["person"] for group in (prior,stable) for q in group["targets"]}
            | {q["person"] for pair in recall["pairs"] for q in pair} | {q["person"] for qs in visual.values() for q in qs})


def allowed_lists(rows,stim_task):
    by_list=defaultdict(list)
    for r in rows:
        if int(r["list"])>0:
            by_list[int(r["list"])].append(r)
    if not stim_task:
        return set(by_list)
    allowed=set()
    for n,events in by_list.items():
        words=[r for r in events if r["trial_type"]=="WORD"]
        if (words and all(r["stim_list"]=="0" and r["stimulation"]=="0" for r in words)
                and not any(r["trial_type"] in ("STIM_ON","STIM_OFF") or r["stimulation"]=="1" for r in events)):
            allowed.add(n)
    return allowed


def make_pairs(blocks,split,fs,first_seen):
    cells={side:[[],[]] for side in ("train","test")}
    for n,b in blocks.items():
        if max(abs((j-b["samples"][0])/fs-(t-b["times"][0])) for j,t in zip(b["samples"],b["times"]))>.1:
            continue
        for k,(w,c) in enumerate(zip(b["words"],b["categories"])):
            if c not in ANIMAL|TOOL or not clean_window(b,k) or b["categories"][k-1] in ANIMAL|TOOL:
                continue
            side=split[w]
            if side=="test" and first_seen[w]!=b["times"][k]:
                continue
            cells[side][int(c in TOOL)].append((n,k,w,b["durations"][k]))
    pairs={}
    for side,(animals,tools) in cells.items():
        opts=[]
        for a,t in product(animals,tools):
            if a[0]==t[0] or a[3]!=t[3] or blocks[a[0]]["words"]==blocks[t[0]]["words"]:
                continue
            matched=(a[1]==t[1] and len(a[2])==len(t[2]))
            if side=="train" or matched:
                opts.append((a,t,matched))
        pairs[side]=opts
    return pairs


def choose_question(blocks,pairs,task,p,s):
    best=None
    for animal,tool,_ in pairs["test"]:
        cutoff=min(blocks[item[0]]["times"][0] for item in (animal,tool))
        for ref_a,ref_t,strict in pairs["train"]:
            if any(blocks[item[0]]["times"][-1]+blocks[item[0]]["durations"][-1]>=cutoff for item in (ref_a,ref_t)):
                continue
            events=(ref_a,ref_t,animal,tool)
            if len({tuple(blocks[item[0]]["words"]) for item in events})!=4:
                continue
            chosen=[sorted((ref_a,ref_t)),sorted((animal,tool))]
            coords=[[[n,k] for n,k,w,d in pair] for pair in chosen]
            h=digest(json_bytes(["exo-catfr-calibration-v1",task,p,s,coords]))
            priority=(not strict,h)
            if best is None or priority<best[0]:
                best=(priority,dict(task=task,person=p,session=s,strict=strict,slots=coords,
                                    words=[[v[2] for v in pair] for pair in chosen],
                                    tool=[chosen[0].index(ref_t),chosen[1].index(tool)]))
    return best


def visit_data(repo,blob,p,s,task,lex):
    blocks=study_blocks(repo,blob,p,s,lex,task=task,pool=SOURCES[task][3])
    raw=git(repo,"cat-file","blob",blob).decode("utf-8-sig")
    rows=list(csv.DictReader(io.StringIO(raw),delimiter="\t"))
    allowed=allowed_lists(rows,task!="catFR1")
    first_seen={}
    for r in rows:
        if r["trial_type"]=="WORD" and int(r["list"])>0:
            word=r["item_name"].strip().upper()
            t=float(r["onset"])
            first_seen[word]=min(t,first_seen.get(word,t))
    return {n:b for n,b in blocks.items() if n in allowed},first_seen


def make_plan(root):
    old=previous_people(root)
    lex=json.loads(git(repo_path(root,"catFR1"),"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    split=word_split(lex)
    best={}
    counts={}
    for task,(_,rev,_,_) in SOURCES.items():
        repo=repo_path(root,task)
        tree=blob_index(repo,rev)
        pattern=re.compile(r"sub-([^/]+)/ses-(\d+)/ieeg/sub-\1_ses-\2_task-"+task+r"_events.tsv")
        people=defaultdict(set)
        for path,blob in tree.items():
            m=pattern.fullmatch(path)
            if not m:
                continue
            p,s=m[1],int(m[2])
            stem=prefix(p,s,task)+"_acq-bipolar"
            if not all(stem+suffix in tree for suffix in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
                continue
            people["source"].add(p)
            if p in old:
                continue
            people["independent"].add(p)
            blocks,seen=visit_data(repo,blob,p,s,task,lex)
            fs=float(json.loads(git(repo,"cat-file","blob",tree[stem+"_ieeg.json"]))["SamplingFrequency"])
            opts=make_pairs(blocks,split,fs,seen)
            if opts["test"]:
                people["matched_test"].add(p)
            q=choose_question(blocks,opts,task,p,s)
            if q:
                people["calibration"].add(p)
                if q[1]["strict"]:
                    people["strict"].add(p)
                if p not in best or q[0]<best[p][0]:
                    best[p]=q
        counts[task]={k:len(people[k]) for k in ("source","independent","matched_test","calibration","strict")}
    plan=[q for _,q in sorted(best.values(),key=lambda x:x[1]["person"])]
    return plan,dict(plan_sha256=digest(json_bytes(plan)),sources=counts,people=len(plan),strict=sum(q["strict"] for q in plan))


def frozen_training(root):
    folder=root/"catfr-visible-category"
    qs=previous_plan(root,"catfr-visible-category","catfr-visible-category")["train"]
    rows=verified(folder/"ledger.json",DOCS/"catfr-visible-category-features.json","ledger_sha256")["train"]
    if [q["person"] for q in qs]!=[r["person"] for r in rows]:
        raise ValueError("Frozen donors differ")
    x=[np.asarray(r["features"])[[1-q["tool"],q["tool"]]] for q,r in zip(qs,rows) if r["status"]=="usable"]
    if len(x)!=66:
        raise ValueError("Frozen donor count differs")
    return np.stack(x)


def prepare(root,plan,cache,workers):
    model=frozen_training(root)
    lex=json.loads(git(repo_path(root,"catFR1"),"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    trees={}
    for task in sorted({q["task"] for q in plan}):
        _,rev,annex,_=SOURCES[task]
        repo=repo_path(root,task)
        trees[task]=(repo,blob_index(repo,rev),{k.split("/")[-1]:v for k,v in blob_index(repo,annex).items() if k.endswith(".edf.log.rmet")})
    def extract(item):
        task,p,s,coords=item
        repo,tree,versions=trees[task]
        row=dict(task=task,person=p,session=s)
        e=None
        try:
            e,fs,_=session_reader(repo,tree,versions,cache,p,s,task=task,dataset=SOURCES[task][0])
            blocks,_=visit_data(repo,tree[prefix(p,s,task)+"_events.tsv"],p,s,task,lex)
            ref,good=features(e,fs,blocks,coords[0])
            if good.sum()<4:
                raise Unusable("reference_channel_count")
            xs=list(pooled(ref[:,:,good,:]))
            channels=[int(good.sum())]
            for slot in coords[1]:
                x,valid=features(e,fs,blocks,[slot])
                mask=good & valid
                if mask.sum()<4:
                    raise Unusable("test_channel_count")
                xs.append(pooled(x[0][:,mask,:]))
                channels.append(int(mask.sum()))
            scores=decisions(model,np.stack(xs))[:,:2]
            row.update(status="usable",channels=channels,scores=scores.tolist())
        except Unusable as err:
            row["status"]=str(err)
        if e is not None:
            row["receipt"]=dict(spec=e.source.spec,parts=e.source.parts)
        return row
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(extract,[(q["task"],q["person"],q["session"],q["slots"]) for q in plan]))


def summarize(pairs):
    if not pairs:
        return dict(people=0,gate=False)
    rates=defaultdict(list)
    for q,r in pairs:
        x=np.asarray(r["scores"])
        if x.shape!=(4,2) or not np.isfinite(x).all():
            raise ValueError("Missing or nonfinite scores")
        signs=np.array([1 if i==q["tool"][1] else -1 for i in (0,1)])
        cut=x[:2].mean(0)
        for col,k in enumerate(("post","pre")):
            y=x[2:,col]
            for method,margins in (("fixed",y),("personal",y-cut[col])):
                values=[win(v) for v in margins*signs]
                rates[k+"_"+method].append(sum(values)/2)
            rates[k+"_pair"].append(win(y[q["tool"][1]]-y[1-q["tool"][1]]))
    n=len(pairs)
    met={}
    for k,vs in rates.items():
        scale=1 if k.endswith("_pair") else 2
        met[k]=dict(credit=sum(vs)*scale,decisions=n*scale,mean=float(np.mean(vs)),interval=ci(vs))
    post=np.asarray(rates["post_personal"])
    tests={k:dict(**comparison(d.tolist()),interval=ci(d)) for k,d in
           (("gain",post-rates["post_fixed"]),("chance",post-.5),("pre",post-rates["pre_personal"]))}
    return dict(people=n,methods=met,comparisons=tests,gate=n>=20 and all(t["difference"]>0 and t["p"]<=.05 for t in tests.values()))


def evaluate(plan,ledger):
    if [(q["task"],q["person"],q["session"]) for q in plan]!=[(r["task"],r["person"],r["session"]) for r in ledger]:
        raise ValueError("Participant ledger differs")
    pairs=[(q,r) for q,r in zip(plan,ledger) if r["status"]=="usable"]
    return {k:summarize([(q,r) for q,r in pairs if q["strict"]==strict]) for k,strict in (("strict",True),("exploratory",False))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("root","output")),("prepare",("root","plan","cache","output")),("score",("plan","ledger"))):
        child=sub.add_parser(cmd)
        for name in names:
            child.add_argument(name,type=Path)
        if cmd=="prepare":
            child.add_argument("--workers",type=int,default=8)
    a=parser.parse_args()
    if a.cmd=="plan":
        data,info=make_plan(a.root)
    else:
        plan=verified(a.plan,DOCS/"catfr-personal-calibration-plan.json","plan_sha256")
        if a.cmd=="score":
            ledger=verified(a.ledger,DOCS/"catfr-personal-calibration-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,ledger),sort_keys=True,indent=2))
            return
        data=prepare(a.root,plan,a.cache,a.workers)
        info=dict(plan_sha256=digest(json_bytes(plan)),ledger_sha256=digest(json_bytes(data)),coverage=dict(Counter(r["status"] for r in data)))
    a.output.write_bytes(json_bytes(data))
    print(json.dumps(info,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
