"""Recompute held repetition decisions from independent EDF byte offsets and raw WORD labels."""
import argparse
import csv
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.repfr_word_audit import load_session, require


def study(repo,revision,p,s):
    stem = f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-RepFR1_events.tsv"
    raw = subprocess.check_output(["git","-C",str(repo),"show",revision+":"+stem]).decode("utf-8-sig")
    return {(int(r["list"]),int(r["serialpos"])):(r["item_name"].strip().upper(),r["stim_file"])
            for r in csv.DictReader(io.StringIO(raw),delimiter="\t") if r["trial_type"]=="WORD" and int(r["list"])>0}


def old_targets(repo,revision,previous):
    old = {}
    for p,groups in previous.items():
        events,words,seqs = {},set(),set()
        for group in groups:
            for q in group:
                s,n = q["session"],q["list"]
                if s not in events:
                    events[s]=study(repo,revision,p,s)
                seq=tuple(events[s][n,k][0] for k in range(27))
                seqs.add(seq)
                words.update(seq[k] for k in q["slots"][0])
        old[p]=words,seqs
    return old


def verify_side(pairs,events,meta,old,fs):
    labels,used,balance = {},set(),Counter()
    for pair in pairs:
        attributes=[]
        for y,(n,k) in enumerate(pair):
            rows=events[n]
            w,_,t,d=rows[k]
            sequence=tuple(rows[i][0] for i in range(27))
            require(sequence not in old[1] and w not in old[0],"Prior task reused")
            require(w not in used and sequence.count(w)==3 and sequence[:k].count(w)==y,"Wrong repetition label")
            used.add(w)
            require(k>0 and d>=.675 and rows[k-1][0]!=w and rows[k-1][3]>0 and
                    t-rows[k-1][2]-rows[k-1][3]>=.575,"Invalid baseline or display")
            require((k==26 or rows[k+1][2]>=t+.675),"Next word inside query")
            require(max(abs((value[1]-rows[0][1])/fs-(value[2]-rows[0][2])) for value in rows.values())<=.1,
                    "Clock mismatch")
            attributes.append((k,len(w),meta[n,k][1],d))
            balance[n]+=1 if y else -1
            labels[n,k]=y
        require(pair[0][0]!=pair[1][0] and attributes[0]==attributes[1],"Pair mismatch")
    require(not any(balance.values()),"List masks reveal the class")
    return labels,used,set(balance)


def profile(x,fs):
    freq=np.fft.rfftfreq(x.shape[-1],1/fs)
    spectrum=abs(np.fft.rfft((x-x.mean(-1,keepdims=True))*np.hanning(x.shape[-1])))**2
    power=np.stack([spectrum[...,(freq>=lo)&(freq<hi)].mean(-1) for lo,hi in
                    ((4,8),(8,14),(14,30),(30,50),(70,100))],axis=-1)
    logs=np.log(np.maximum(1e-12,power))
    return logs-logs.mean(-1,keepdims=True)


def session_scores(v,raw,meta,old):
    events,fs,channels,bounds,read=raw
    tr,words0,lists0=verify_side(v["train"],events,meta,old,fs)
    te,words1,lists1=verify_side(v["test"],events,meta,old,fs)
    for names,lists in ((words0,lists1),(words1,lists0)):
        require(not names.intersection(r[0] for n in lists for r in events[n].values()),"Test word appeared in training")
    require(max(t[2] for n in lists0 for t in events[n].values()) <
            min(t[2] for n in lists1 for t in events[n].values()),"Visits not temporally separated")
    train,held=sorted(tr),sorted(te)
    labels=np.array([tr[slot] for slot in train])
    count=0
    scores=np.zeros((len(held),4))
    for ch in channels:
        x=np.array([[read(ch,events[n][k][1]+round(off*fs),round(.5*fs)) for off in (-.55,.15)]
                    for n,k in train+held],dtype=float)
        lo,hi=bounds[ch]
        if np.any(x.max(-1)==x.min(-1)) or np.any(((x>=hi)|(x<=lo)).mean(-1)>.01):
            continue
        count+=1
        trf,heldf=np.split(profile(x,fs),[len(train)])
        def linear(a,b,test):
            center=(a.mean(0)+b.mean(0))/2
            slope=(b.mean(0)-a.mean(0))/np.maximum(.0625,(a.var(0)+b.var(0))/2)
            return ((test-center)*slope).sum(-1)
        for col,phase in enumerate((1,0)):
            scores[:,col]+=linear(trf[labels==0,phase],trf[labels==1,phase],heldf[:,phase])
        scores[:,2:]+=linear(trf[:,0],trf[:,1],heldf)
    return scores,np.array([te[slot] for slot in held]),count


def audit(repo,cache,previous,plan,ledger,result,revision):
    excluded=old_targets(repo,revision,previous)
    credit=defaultdict(Counter)
    error=0.
    for v,r in zip(plan,ledger):
        require((r["person"],r["session"])==(v["person"],v["session"]),"Wrong session")
        if r["status"]!="usable":
            continue
        p,s=v["person"],v["session"]
        meta=study(repo,revision,p,s)
        x,y,n=session_scores(v,load_session(repo,cache,revision,r["receipt"]),meta,excluded.get(p,(set(),set())))
        require(n==r["channels"],"Channel count changed")
        e=float(np.max(abs(x-np.asarray(r["scores"]))))
        require(e<1e-8,"Raw decision scores differ")
        error=max(error,e)
        def hits(z):
            return np.where(abs(z)<=1e-10,.5,z>0)
        a,b = [hits(x[:,i]*(2*y-1)) for i in (0,1)]
        credit[p].update(dict(n=len(y),post=a.sum(),pre=b.sum(),first=a[y==0].sum(),second=a[y==1].sum(),
                              onset=hits(-x[:,2]).sum()+hits(x[:,3]).sum()))
    means={}
    for k,factor in (("first",.5),("second",.5),("post",1),("pre",1),("onset",2)):
        means[k]=np.array([v[k]/(factor*v["n"]) for v in credit.values()])
        expected=result["methods"][k]
        require(sum(v[k] for v in credit.values())==expected["credit"] and
                abs(means[k].mean()-expected["mean"])<1e-12,"Outcome differs")
    for k,d in (("chance",means["post"]-.5),("pre",means["post"]-means["pre"]),("onset_chance",means["onset"]-.5)):
        w,l=int(sum(d>0)),int(sum(d<0))
        p=binomtest(w,w+l,alternative="greater").pvalue if w+l else 1.
        require((w,l,p)==tuple(result["comparisons"][k][f] for f in ("wins","losses","p")),"Subject-level test differs")
    return dict(people=len(credit),windows=sum(v["n"] for v in credit.values()),max_abs_score_difference=error)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("repo","cache","previous","plan","ledger","result"):
        parser.add_argument(key,type=Path)
    a=parser.parse_args()
    revision=json.loads((Path(__file__).resolve().parents[1]/"docs/repfr-state-plan.json").read_bytes())["revision"]
    inputs=[json.loads(f.read_bytes()) for f in (a.previous,a.plan,a.ledger,a.result)]
    print(json.dumps(audit(a.repo,a.cache,*inputs,revision),indent=2,sort_keys=True))
