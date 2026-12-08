"""Audit oral-report labels and refit the sealed predictions from EDF byte ranges."""
import argparse
import csv
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.repfr_state_audit import old_targets, profile, study
from tools.repfr_word_audit import load_session, require


def exclusions(repo,revision,previous,state):
    out=old_targets(repo,revision,previous)
    for v in state:
        p,s=v["person"],v["session"]
        words,seqs=out.setdefault(p,(set(),set()))
        events=study(repo,revision,p,s)
        for side in ("train","test"):
            for pair in v[side]:
                for n,k in pair:
                    words.add(events[n,k][0])
                    seqs.add(tuple(events[n,i][0] for i in range(27)))
    return out


def oral(repo,revision,p,s,task="RepFR1"):
    path=f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-{task}_events.tsv"
    raw=subprocess.check_output(["git","-C",str(repo),"show",revision+":"+path]).decode("utf-8-sig")
    groups=defaultdict(list)
    for r in csv.DictReader(io.StringIO(raw),delimiter="\t"):
        if r["trial_type"] in ("REC_START","REC_END","REC_WORD"):
            groups[int(r["list"])].append((r["trial_type"],float(r["onset"]),r["item_name"].strip().upper()))
    return groups


def fitted(x0,x1,targets):
    m0,m1=x0.mean(0),x1.mean(0)
    direction=(m1-m0)/np.maximum(.0625,(x0.var(0)+x1.var(0))/2)
    return np.sum((targets-(m0+m1)/2)*direction,axis=(-2,-1))


def reconstruct(repo,cache,revision,plan,r,old):
    person=r["person"]
    look={}
    reports={}
    for s,receipt in r["receipts"].items():
        index=int(s)
        look[index]=load_session(repo,cache,revision,receipt,with_ids=True)
        reports[index]=oral(repo,revision,person,index)
    samples={}
    timing={}
    meta={}
    for side in ("train","test"):
        seen,seen_lists=set(),set()
        pairs=[]
        lists=[]
        bounds=[]
        direction=[]
        targets=[]
        for s,n,i,j in plan[side]:
            events,fs,channels,limits,read,ids=look[s]
            block=events[n]
            seq=tuple(block[k][0] for k in range(27))
            require(seq not in old[1] and (s,n) not in seen_lists,"Reused list")
            seen_lists.add((s,n))
            a,b=seq[i],seq[j]
            require(a!=b and len(a)==len(b) and abs(i-j)<=3 and block[i][3]==block[j][3],"Invalid match")
            require(not {a,b} & (seen|old[0]),"Target word reuse")
            seen.update((a,b))
            target_events=reports[s][n]
            begin=[t for kind,t,_ in target_events if kind=="REC_START"]
            end=[t for kind,t,_ in target_events if kind=="REC_END"]
            require(len(begin)==len(end)==1 and block[26][2]+block[26][3]<=begin[0]<end[0],"Invalid recall interval")
            uttered=Counter()
            for kind,t,w in target_events:
                if kind=="REC_WORD":
                    require(begin[0]<=t<=end[0],"Report outside recall interval")
                    uttered[w]+=1
            require(uttered[a]==0 and uttered[b]==1,"Incorrect answer")
            direction.append(i<j)
            bounds.append(((s,block[0][2]),(s,block[26][2])))
            require(max(abs((e[1]-block[0][1])/fs-(e[2]-block[0][2])) for e in block.values())<=.1,
                    "Clock mismatch")
            for k in (i,j):
                w,sample,t,d=block[k]
                occurrences=[pos for pos,v in enumerate(seq) if v==w]
                require(len(occurrences)==3 and occurrences[-1]==k and k>0 and seq[k-1]!=w,"Not a clean last presentation")
                require(d>=.675 and block[k-1][3]>0 and t-block[k-1][2]-block[k-1][3]>=.575
                        and (k==26 or block[k+1][2]-t>=.675),"Presentation window contaminated")
                timing[s,n,k]=np.array(occurrences)[None,:]/26
                data={}
                for ch in channels:
                    x=np.stack([read(ch,sample+round(off*fs),round(.5*fs)) for off in (-.55,.15)]).astype(float)
                    lo,hi=limits[ch]
                    if np.any(x.min(-1)==x.max(-1)) or np.any(((x<=lo)|(x>=hi)).mean(-1)>.01):
                        continue
                    data[ids[ch]]=profile(x,fs)
                samples[s,n,k]=data
            lists.append(set(seq))
            targets.append({a,b})
            pairs.append(((s,n,i),(s,n,j)))
        require(sum(direction)*2==len(direction),"Order unbalanced")
        meta[side]=(pairs,targets,lists,bounds)
    train,trainwords,trainlists,earlier=meta["train"]
    test,testwords,testlists,later=meta["test"]
    require(max(end for _,end in earlier)<min(start for start,_ in later),"Chronological split failed")
    for a,b in ((trainwords,testlists),(testwords,trainlists)):
        require(not set.union(*a) & set.union(*b),"Word leakage")
    shared=sorted(set.intersection(*(set(v) for v in samples.values())))
    require(len(shared)==r["channels"] and len(shared)>=4,"Common channel mismatch")
    def signal(event):
        return np.stack([samples[event][k] for k in shared],axis=1)
    x0,x1=[np.stack([signal(pair[i]) for pair in train]) for i in (0,1)]
    held=sorted(e for pair in test for e in pair)
    xt=np.array([signal(e) for e in held])
    t0,t1=[np.array([timing[pair[i]] for pair in train]) for i in (0,1)]
    both=np.concatenate((x0,x1))
    z=np.column_stack((fitted(x0[:,1],x1[:,1],xt[:,1]),fitted(x0[:,0],x1[:,0],xt[:,0]),
                       fitted(both[:,0],both[:,1],xt),fitted(t0,t1,np.array([timing[e] for e in held]))))
    def compact(x):
        # Compute one percentile plane at a time across the channel axis.
        return np.stack([np.percentile(x,q,axis=-2) for q in (25,50,75)],axis=-2)
    return dict(scores=z,held=held,test=test,testwords=set.union(*testwords),testlists=set.union(*testlists),
                trainwords=trainwords,trainlists=trainlists,x0=compact(x0),x1=compact(x1),xt=compact(xt))


def audit(repo,cache,revision,prior,state,plan,ledger,result):
    old=exclusions(repo,revision,prior,state)
    usable={r["person"]:r for r in ledger if r["status"]=="usable"}
    data={p:reconstruct(repo,cache,revision,plan[p],r,old.get(p,(set(),set()))) for p,r in usable.items()}
    observed=defaultdict(list)
    total=Counter()
    error=0.
    def hits(x):
        x=np.asarray(x)
        return np.where(abs(x)<=1e-10,.5,x>0)
    for p,h in data.items():
        row=usable[p]
        secondary=[]
        for d,v in data.items():
            if d!=p:
                for start in range(0,len(v["trainwords"]),2):
                    group=slice(start,start+2)
                    if (not set.union(*v["trainwords"][group]) & h["testlists"] and
                            not set.union(*v["trainlists"][group]) & h["testwords"]):
                        secondary.extend((d,i) for i in (start,start+1))
        require(len(secondary)==row["other_training_pairs"],"Donor training pool mismatch")
        score=h["scores"]
        error=max(error,float(np.max(abs(score-row["scores"]))))
        matrices=[("post",score[:,0]),("pre",score[:,1]),("schedule",score[:,4])]
        if secondary:
            a,b=[np.stack([data[d][key][i] for d,i in secondary]) for key in ("x0","x1")]
            alternative=np.column_stack([fitted(a[:,col],b[:,col],h["xt"][:,col]) for col in (1,0)])
            error=max(error,float(np.max(abs(alternative-row["other_scores"]))))
            matrices.extend((name,alternative[:,c]) for c,name in enumerate(("other_post","other_pre")))
        index={e:i for i,e in enumerate(h["held"])}
        for k,column in matrices:
            credit=hits([column[index[rep]]-column[index[no]] for no,rep in h["test"]])
            total[k]+=credit.sum()
            observed[k].append(credit.mean())
        on=hits(np.concatenate((-score[:,2],score[:,3])))
        observed["onset"].append(on.mean())
        total["onset"]+=on.sum()
    require(error<1e-8,"Independent decision score mismatch")
    for k,values in observed.items():
        expected=result["other_training"][k[6:]] if k.startswith("other_") else result["methods"][k]
        require(expected["credit"]==total[k] and abs(np.mean(values)-expected["mean"])<1e-12,"Aggregate mismatch")
    rates=np.array(observed["post"])
    for k,d in (("chance",rates-.5),("pre",rates-observed["pre"]),("schedule",rates-observed["schedule"]),
                ("onset_chance",np.array(observed["onset"])-.5)):
        w,l=int(sum(d>0)),int(sum(d<0))
        value=binomtest(w,w+l,alternative="greater").pvalue if w+l else 1.
        require((w,l,value)==tuple(result["comparisons"][k][f] for f in ("wins","losses","p")),"Test mismatch")
    return dict(people=len(data),credit=dict(total),max_score_difference=error)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","prior","state","plan","ledger","result"):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    revision=json.loads((Path(__file__).resolve().parents[1]/"docs/repfr-report-plan.json").read_bytes())["revision"]
    inputs=[json.loads(f.read_bytes()) for f in (a.prior,a.state,a.plan,a.ledger,a.result)]
    print(json.dumps(audit(a.repo,a.cache,revision,*inputs),indent=2,sort_keys=True))
