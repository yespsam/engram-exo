"""Independently verify the cohort, recall labels, EDF windows and all nested training fits."""
import argparse
import json
import subprocess
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.repfr_report_audit import fitted, oral
from tools.repfr_state_audit import profile
from tools.repfr_word_audit import load_session, require


def visits(repo,revision,task):
    names=subprocess.check_output(["git","-C",str(repo),"ls-tree","-r","--name-only",revision]).decode().splitlines()
    out=defaultdict(set)
    for key in names:
        if "/ieeg/" in key and key.endswith(f"_task-{task}_events.tsv"):
            p,s=key.split("/")[:2]
            out[p.removeprefix("sub-")].add(int(s.removeprefix("ses-")))
    return out


def participant(repo,cache,rev,row,questions,prior):
    p=row["person"]
    s=questions["train"][0][0]
    require(row["receipt"]["spec"]["path"].startswith(f"sub-{p}/ses-{s}/ieeg/"),"Wrong EDF participant")
    native,fs,channels,bounds,read=load_session(repo,cache,rev,row["receipt"])
    reports=oral(repo,rev,p,s,task="FR1")
    omit=set()
    old_words=set()
    for group in prior.values():
        for q in group:
            for side in ("forward","reverse"):
                person,n,_=q[side]
                if p==person:
                    omit.add(n)
                    old_words.update(q["words"])
    old_sequences={tuple(native[n][k][0] for k in range(1,13)) for n in omit if set(native[n])==set(range(1,13))}
    sets=[]
    times=[]
    wordsets=[]
    slots={}
    pairs={}
    for side in ("train","test"):
        lists,words,targets=set(),set(),set()
        ordered=[]
        directions=[]
        stamps=[]
        pairs[side]=[]
        for session,n,i,j in questions[side]:
            require(session==s and n not in lists|omit,"Reused list or unknown visit")
            block=native[n]
            seq=tuple(block[k][0] for k in range(1,13))
            require(len(set(seq))==12 and seq not in old_sequences,"Reused or repeated word sequence")
            a,b=seq[i],seq[j]
            require(not {a,b} & (old_words|targets) and len(a)==len(b) and abs(i-j)<=3
                    and block[i+1][3]==block[j+1][3],"Candidate mismatch")
            rec=reports[n]
            start=[t for kind,t,_ in rec if kind=="REC_START"]
            end=[t for kind,t,_ in rec if kind=="REC_END"]
            require(len(start)==len(end)==1 and block[12][2]+block[12][3]<=start[0]<end[0],"Invalid recall window")
            spoken=Counter()
            for kind,t,w in rec:
                if kind=="REC_WORD":
                    require(start[0]<=t<=end[0],"Recall outside interval")
                    spoken[w]+=1
            require(spoken[a]==0 and spoken[b]==1,"Reported-word answer differs")
            require(max(abs((block[k][1]-block[1][1])/fs-(block[k][2]-block[1][2])) for k in block)<=.1,"Clock mismatch")
            for k in (i,j):
                w,sample,t,d=block[k+1]
                require(k>=1 and d>=.675 and block[k][3]>0 and t-block[k][2]-block[k][3]>=.575
                        and (k==11 or block[k+2][2]-t>=.675),"Invalid signal window")
                slots[n,k]=sample
                ordered.append((n,k))
            directions.append(i<j)
            lists.add(n)
            words.update(seq)
            targets.update((a,b))
            stamps.append((block[1][2],block[12][2]))
            pairs[side].append(((n,i),(n,j)))
        require(len(pairs[side]) in ((8,) if side=="train" else (4,6,8)),"Wrong dose or test size")
        require(all(directions[i]!=directions[i+1] for i in range(0,len(directions),2)),"Order control broken")
        sets.append(lists)
        times.append(stamps)
        wordsets.append((targets,words))
    require(not sets[0]&sets[1] and max(b for _,b in times[0])<min(a for a,_ in times[1]),"Chronology mismatch")
    require(not wordsets[0][0]&wordsets[1][1] and not wordsets[1][0]&wordsets[0][1],"Cross-side word leakage")

    order=sorted(slots)
    eligible=[]
    for ch in channels:
        raw=np.array([[read(ch,slots[key]+round(t*fs),round(.5*fs)) for t in (-.55,.15)] for key in order],float)
        low,high=bounds[ch]
        if np.any(raw.min(-1)==raw.max(-1)) or np.any(((raw<=low)|(raw>=high)).mean(-1)>.01):
            continue
        eligible.append(profile(raw,fs))
    require(len(eligible)==row["channels"] and len(eligible)>=4,"Electrode mismatch")
    bank=dict(zip(order,np.stack(eligible,axis=2)))
    a,b=[np.stack([bank[pair[i]] for pair in pairs["train"]]) for i in (0,1)]
    held=sorted(v for pair in pairs["test"] for v in pair)
    y=np.stack([bank[key] for key in held])
    together=np.concatenate((a,b))
    trpos=[np.array([pair[i][1]/11 for pair in pairs["train"]]).reshape(-1,1,1) for i in (0,1)]
    tepos=np.array([k/11 for _,k in held]).reshape(-1,1,1)
    full=np.column_stack((fitted(a[:,1],b[:,1],y[:,1]),fitted(a[:,0],b[:,0],y[:,0]),
                          fitted(together[:,0],together[:,1],y),fitted(*trpos,tepos)))
    error=float(np.max(abs(full-row["scores"])))
    matrix={"train8":full[:,0:1],"pre":full[:,1:2],"position":full[:,4:5]}
    for dose,count in ((2,1),(4,2)):
        cols=[]
        for combo in combinations(range(4),count):
            index=[k for h in combo for k in (2*h,2*h+1)]
            cols.append(fitted(a[index,1],b[index,1],y[:,1]))
        small=np.column_stack(cols)
        error=max(error,float(np.max(abs(small-row["reduced"][str(dose)]))))
        matrix[f"train{dose}"]=small
    require(error<1e-8,"Independent decision scores differ")
    def hits(v):
        return np.where(abs(v)<=1e-10,.5,v>0)
    out={}
    for name,m in matrix.items():
        margins=np.stack([m[held.index(pos)]-m[held.index(neg)] for neg,pos in pairs["test"]])
        out[name]=float(hits(margins).mean(axis=1).sum())
    out["onset"]=float(hits(np.concatenate((-full[:,2],full[:,3]))).sum())
    return out,len(pairs["test"]),error


def audit(repo,rep,cache,prior,plan,ledger,result,lock):
    first=visits(repo,lock["revision"],"FR1")
    previous=visits(rep,lock["repfr_revision"],"RepFR1")
    require(len(set(first)&set(previous))==lock["shared_ids"] and all(p not in previous and len(first[p])==1 for p in plan),
            "Independent participant condition failed")
    require([r["person"] for r in ledger]==sorted(plan),"Participant list differs")
    amounts=Counter()
    rates=defaultdict(list)
    error=0.
    n=0
    for row in ledger:
        if row["status"]!="usable":
            continue
        scores,count,diff=participant(repo,cache,lock["revision"],row,plan[row["person"]],prior)
        amounts.update(scores)
        for k,x in scores.items():
            rates[k].append(x/(count*(4 if k=="onset" else 1)))
        error=max(error,diff)
        n+=count
    require(n==result["queries"] and len(rates["train8"])==result["people"],"Denominator mismatch")
    for k,x in rates.items():
        m=result["methods"][k]
        require(abs(amounts[k]-m["credit"])<1e-8 and abs(np.mean(x)-m["mean"])<1e-12,"Accuracy mismatch")
    a=np.array(rates["train8"])
    for k,d in (("chance",a-.5),("pre",a-rates["pre"]),("position",a-rates["position"]),
                ("more_training",a-rates["train2"]),("onset_chance",np.array(rates["onset"])-.5)):
        w,l=int(np.sum(d>0)),int(np.sum(d<0))
        p=binomtest(w,w+l,alternative="greater").pvalue if w+l else 1.
        require((w,l,p)==tuple(result["comparisons"][k][x] for x in ("wins","losses","p")),"Sign test differs")
    return dict(people=result["people"],test_pairs=n,credit=dict(amounts),max_score_difference=error)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("fr_repo","rep_repo","cache","old","plan","ledger","result"):
        p.add_argument(name,type=Path)
    args=p.parse_args()
    base=Path(__file__).resolve().parents[1]/"docs"
    inputs=[json.loads(f.read_bytes()) for f in (args.old,args.plan,args.ledger,args.result,base/"fr-report-dose-plan.json")]
    print(json.dumps(audit(args.fr_repo,args.rep_repo,args.cache,*inputs),indent=2,sort_keys=True))
