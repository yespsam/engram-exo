"""Predict which of two matched, triply presented words the participant will later report."""
import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import Unusable, blob_index
from tools.fr_onset import ci, classify, verified
from tools.fr_order import digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_visible import comparison, prefix, session_reader, win
from tools.repfr_report_inventory import remaining_visits, report_pairs
from tools.repfr_state import decisions, features
from tools.repfr_word import ANNEX, DATASET, REV, TASK, study_blocks


def clean_window(block,k):
    times,durations=block["times"],block["durations"]
    return (k>0 and block["words"][k]!=block["words"][k-1] and durations[k]>=.675 and durations[k-1]>0
            and times[k]-times[k-1]-durations[k-1]>=.575
            and (k+1==len(times) or times[k+1]-times[k]>=.675))


def balanced_side(candidates, opposite):
    # Choose two different lists with opposite last-position order in each step.
    cells=[[],[]]
    for key,words,q in candidates:
        if not opposite.intersection(words):
            cells[int(q[3]>q[2])].append((key,words,q))
    for cell in cells:
        cell.sort()
    used_lists,used_words,selected=set(),set(),[]
    for _,words,q in cells[0]:
        if tuple(q[:2]) in used_lists or used_words.intersection(words):
            continue
        for _,other,r in cells[1]:
            if (q[:2]==r[:2] or tuple(r[:2]) in used_lists or set(words).intersection(other)
                    or used_words.intersection(other)):
                continue
            selected.extend((q,r))
            used_words.update(words+other)
            used_lists.update((tuple(q[:2]),tuple(r[:2])))
            break
    return selected


def split_person(records):
    ordered=sorted(records,key=lambda r:(r[0],r[1],r[2]))
    best,merit=None,(0,0)
    for cut in range(2,len(ordered)-1):
        a,b=ordered[cut-1],ordered[cut]
        if a[0]==b[0] and a[3]>=b[1]:
            continue
        halves=(ordered[:cut],ordered[cut:])
        vocabulary=[{w for _,_,_,_,words,_ in half for w in words} for half in halves]
        train,test=[balanced_side([q for *_,qs in side for q in qs],blocked)
                    for side,blocked in zip(halves,reversed(vocabulary))]
        value=min(len(train),len(test)),len(train)+len(test)
        if value[0]>=2 and value>merit:
            merit=value
            best=dict(train=train,test=test)
    return best


def make_plan(repo,previous,state):
    records=defaultdict(list)
    for p,s,lists,recalls,omit in remaining_visits(repo,previous,state):
        for n,b in lists.items():
            qs=[]
            for i,j in report_pairs(b,recalls[n],omit):
                if clean_window(b,i) and clean_window(b,j):
                    q=[s,n,i,j]  # unreported, reported
                    words=(b["words"][i],b["words"][j])
                    key=digest(json_bytes(["exo-repfr-report-v1",p,q]))
                    qs.append((key,words,q))
            if qs:
                records[p].append((s,b["times"][0],n,b["times"][-1],b["words"],qs))
    out={}
    for p,rows in sorted(records.items()):
        split=split_person(rows)
        if split:
            out[p]=split
    return out


def slots(questions):
    return [(s,n,k) for s,n,i,j in questions for k in (i,j)]


def ordered_slots(questions):
    return sorted(slots(questions))


def cross_person(rows):
    usable={p:pack for p,(_,pack) in rows.items() if pack is not None}
    for person,held in usable.items():
        groups=[]
        for donor,other in usable.items():
            if donor==person:
                continue
            words,lists=other["train_words"],other["train_lists"]
            for start in range(0,len(words),2):
                group=slice(start,start+2)
                if any(x & held["held_words"] for x in lists[group]):
                    continue
                if any(x & held["held_list_words"] for x in words[group]):
                    continue
                groups.append(other["fit"][group])
        row=rows[person][0]
        row["other_training_pairs"]=2*len(groups)
        if groups:
            scores=decisions(np.concatenate(groups),held["held"])[:,:2]
            row["other_scores"]=scores.tolist()


def prepare(repo,plan,cache,workers):
    tree=blob_index(repo,REV)
    versions={k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX).items() if k.endswith(".edf.log.rmet")}
    def one(person):
        q=plan[person]
        train=slots(q["train"])
        held=ordered_slots(q["test"])
        sessions=sorted({s for s,_,_ in train+held})
        row=dict(person=person,receipts={})
        banks={}
        lookup={}
        data={}
        try:
            for s in sessions:
                e,fs,ids=session_reader(repo,tree,versions,cache,person,s,task=TASK,dataset=DATASET)
                data[s]=study_blocks(repo,tree,prefix(person,s,TASK)+"_events.tsv",person,s)
                which=sorted((n,k) for t,n,k in train+held if s==t)
                values,good=features(e,fs,data[s],which)
                banks[s]={ids[ch]:i for i,ch in enumerate(e.labels) if good[i]}
                for slot,v in zip(which,values):
                    lookup[(s,*slot)]=v
                row["receipts"][str(s)]=dict(spec=e.source.spec,parts=e.source.parts)
            channels=sorted(set.intersection(*(set(ids) for ids in banks.values())))
            if len(channels)<4:
                raise Unusable("insufficient_common_channels")
            indices={s:[ids[ch] for ch in channels] for s,ids in banks.items()}
            def assemble(events):
                return np.stack([np.take(lookup[e],indices[e[0]],axis=1) for e in events])
            def positions(events):
                out=[]
                for s,n,k in events:
                    words=data[s][n]["words"]
                    out.append([i/26 for i,w in enumerate(words) if w==words[k]])
                return np.array(out).reshape(len(out),1,3)
            fit=assemble(train).reshape(-1,2,2,len(channels),5)
            test=assemble(held)
            eeg=decisions(fit,test)
            schedule=classify(positions(train).reshape(-1,2,1,3),positions(held))
            row.update(status="usable",channels=len(channels),scores=np.column_stack((eeg,schedule)).tolist())
            def spatial(x):
                return np.moveaxis(np.quantile(x,[.25,.5,.75],axis=-2),0,-2)
            def wordsets(questions):
                targets,lists=[],[]
                for s,n,i,j in questions:
                    words=data[s][n]["words"]
                    targets.append({words[i],words[j]})
                    lists.append(set(words))
                return targets,lists
            train_w,train_l=wordsets(q["train"])
            held_w,held_l=wordsets(q["test"])
            pack=dict(fit=spatial(fit),held=spatial(test),train_words=train_w,train_lists=train_l,
                      held_words=set.union(*held_w),held_list_words=set.union(*held_l))
        except Unusable as err:
            row["status"]=str(err)
            pack=None
        return person,(row,pack)
    with ThreadPoolExecutor(workers) as pool:
        rows=dict(pool.map(one,sorted(plan)))
    cross_person(rows)
    return [row for row,_ in rows.values()]


def measure(people):
    names=next(iter(people.values()))
    result={}
    for name in names:
        count=sum(v[name][1] for v in people.values())
        rates=[v[name][0]/v[name][1] for v in people.values()]
        result[name]=dict(credit=sum(v[name][0] for v in people.values()),decisions=count,
                          mean=float(np.mean(rates)),interval=ci(rates))
    return result


def evaluate(plan,ledger):
    if [r["person"] for r in ledger]!=sorted(plan):
        raise ValueError("Ledger identity mismatch")
    people,other={},{}
    for r in ledger:
        if r["status"]!="usable":
            continue
        p=r["person"]
        test=plan[p]["test"]
        held=ordered_slots(test)
        if len(set(held))!=len(held) or len(held)!=len(r["scores"]):
            raise ValueError("Duplicate or missing held event")
        by_slot=dict(zip(held,r["scores"]))
        rows=[(by_slot[s,n,i],by_slot[s,n,j]) for s,n,i,j in test]
        scores={}
        for name,col in (("post",0),("pre",1),("schedule",4)):
            scores[name]=(sum(win(rep[col]-absent[col]) for absent,rep in rows),len(rows))
        scores["onset"]=(sum(win(-z[2])+win(z[3]) for z in by_slot.values()),2*len(held))
        people[p]=scores
        if "other_scores" in r:
            if len(r["other_scores"])!=len(held):
                raise ValueError("Missing population scores")
            donors=dict(zip(held,r["other_scores"]))
            other[p]={name:(sum(win(donors[s,n,j][c]-donors[s,n,i][c]) for s,n,i,j in test),len(test))
                      for name,c in (("post",0),("pre",1))}
    if not people:
        return dict(people=0,gate=False)
    rates={k:np.array([v[k][0]/v[k][1] for v in people.values()]) for k in next(iter(people.values()))}
    tests={}
    for key,delta in (("chance",rates["post"]-.5),("pre",rates["post"]-rates["pre"]),
                      ("schedule",rates["post"]-rates["schedule"]),("onset_chance",rates["onset"]-.5)):
        tests[key]=dict(**comparison(delta.tolist()),interval=ci(delta))
    gate=len(people)>=20 and all(tests[k]["difference"]>0 and tests[k]["p"]<=.05 for k in ("chance","pre","schedule"))
    return dict(people=len(people),methods=measure(people),comparisons=tests,gate=gate,
                other_people=len(other),other_training=measure(other) if other else {})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","old_plan","state_plan","output")),
                      ("prepare",("repo","plan","cache","output")),("score",("plan","ledger"))):
        p=sub.add_parser(cmd)
        for name in names:
            p.add_argument(name,type=Path)
        if cmd=="prepare":
            p.add_argument("--workers",type=int,default=8)
    args=parser.parse_args()
    if args.cmd=="plan":
        old=verified(args.old_plan,DOCS/"repfr-word-plan.json","plan_sha256")
        state=verified(args.state_plan,DOCS/"repfr-state-plan.json","plan_sha256")
        result=make_plan(args.repo,old,state)
        info=dict(revision=REV,plan_sha256=digest(json_bytes(result)),people=len(result),
                  train_pairs=sum(len(v["train"]) for v in result.values()),
                  test_pairs=sum(len(v["test"]) for v in result.values()))
    else:
        plan=verified(args.plan,DOCS/"repfr-report-plan.json","plan_sha256")
        if args.cmd=="score":
            rows=verified(args.ledger,DOCS/"repfr-report-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,rows),indent=2,sort_keys=True))
            return
        result=prepare(args.repo,plan,args.cache,args.workers)
        info=dict(revision=REV,annex_revision=ANNEX,plan_sha256=digest(json_bytes(plan)),
                  ledger_sha256=digest(json_bytes(result)),coverage=dict(Counter(r["status"] for r in result)))
    args.output.write_bytes(json_bytes(result))
    print(json.dumps(info,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
