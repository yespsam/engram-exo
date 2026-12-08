"""Check cross-visit labels and scores from the pinned FR1 event logs and EDF byte receipts."""
import argparse
import csv
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.fr_order import REV
from tools.fr_report_dose_audit import visits
from tools.repfr_report_audit import fitted
from tools.repfr_state_audit import profile
from tools.repfr_word import REV as REP_REV
from tools.repfr_word_audit import load_session, require


def source(repo,cache,receipt,p,s):
    stem=f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-FR1"
    require(receipt["spec"]["path"]==stem+"_acq-bipolar_ieeg.edf","Incorrect source")
    session=load_session(repo,cache,REV,receipt,with_ids=True)
    raw=subprocess.check_output(["git","-C",str(repo),"show",REV+":"+stem+"_events.tsv"]).decode("utf-8-sig")
    language=defaultdict(set)
    logs=defaultdict(list)
    for row in csv.DictReader(io.StringIO(raw),delimiter="\t"):
        n,kind=int(row["list"]),row["trial_type"]
        if kind=="WORD":
            language[n].add(Path(row["stim_file"]).name)
        if kind in ("REC_WORD","REC_START","REC_END"):
            logs[n].append((kind,float(row["onset"]),row["item_name"].strip().upper()))
    return session,language,logs


def reconstruct(src,coords):
    (blocks,fs,channels,bounds,read,ids),language,logs=src
    observations=[]
    vocab=set()
    samples=[]
    for n,k in coords:
        block=blocks[n]
        seq=[block[j][0] for j in range(1,13)]
        require(set(block)==set(range(1,13)) and len(set(seq))==12 and len(language[n])==1,"Invalid study list")
        word,sample,t,duration=block[k+1]
        require(k>0 and block[k][3]>0 and duration>=.675 and t-block[k][2]-block[k][3]>=.575
                and (k==11 or block[k+2][2]-t>=.675),"Invalid study window")
        require(all(abs((val[1]-block[1][1])/fs-(val[2]-block[1][2]))<=.1 for val in block.values()),"Event-clock drift")
        starts=[t for kind,t,_ in logs[n] if kind=="REC_START"]
        ends=[t for kind,t,_ in logs[n] if kind=="REC_END"]
        require(len(starts)==len(ends)==1 and block[12][2]+block[12][3]<=starts[0]<ends[0],"Invalid report window")
        spoken=Counter()
        for kind,when,w in logs[n]:
            if kind=="REC_WORD":
                require(starts[0]<=when<=ends[0],"Response outside interval")
                spoken[w]+=1
        observations.append((word,k,duration,next(iter(language[n])),spoken[word]))
        vocab.update(seq)
        samples.append(sample)
    waves={}
    for ch in channels:
        x=np.asarray([[read(ch,sample+round(offset*fs),round(.5*fs)) for offset in (-.55,.15)] for sample in samples],float)
        lo,hi=bounds[ch]
        if np.any(x.min(-1)==x.max(-1)) or np.any(((x<=lo)|(x>=hi)).mean(-1)>.01):
            continue
        waves[ids[ch]]=profile(x,fs)
    return observations,vocab,waves


def percentiles(waves,channels):
    return np.stack([np.percentile(np.stack([waves[c] for c in channels]),q,axis=0) for q in (25,50,75)],axis=-2)


def donors_from_bytes(repo,cache,plan,rows):
    donors={}
    require([r["person"] for r in rows]==sorted(plan),"Incomplete training ledger")
    for row in rows:
        p=row["person"]
        questions=plan[p]
        s=questions[0][0]
        require(len(questions)==8 and all(q[0]==s for q in questions),"Wrong training cohort")
        src=source(repo,cache,row["receipt"],p,s)
        coords=[(n,k) for _,n,a,b in questions for k in (a,b)]
        obs,_,waves=reconstruct(src,coords)
        if len(waves)<4:
            require(row["status"]=="insufficient_good_electrodes","Wrong training exclusion")
            continue
        require(row["status"]=="usable" and row["channels"]==len(waves),"Incorrect training channel count")
        require([o[-1] for o in obs]==[0,1]*8,"Donor reports differ")
        packed=percentiles(waves,sorted(waves)).reshape(8,2,2,3,5)
        groups=[]
        for j in range(0,8,2):
            a,b=questions[j:j+2]
            require((a[2]<a[3])!=(b[2]<b[3]),"Unbalanced calibration group")
            vocab={r[0] for q in (a,b) for r in src[0][0][q[1]].values()}
            groups.append((set(o[0] for o in obs[j*2:j*2+4]),vocab,packed[j:j+2]))
        donors[p]=groups
    return donors


def hits(value):
    return np.where(abs(value)<=1e-10,.5,value>0)


def audit(repo,rep,cache,plan,ledger,result,stable_prior=None):
    first=visits(repo,REV,"FR1")
    other=visits(rep,REP_REV,"RepFR1")
    people={q["person"] for q in plan["targets"]}
    require(not (people & plan["donors"].keys()) and not ((people|plan["donors"].keys()) & other.keys())
            and all(len(first[p])==1 for p in plan["donors"]) and all(len(first[p])>=2 for p in people),"Cohort mismatch")
    stable=stable_prior is not None
    if stable:
        require(not people & {q["person"] for q in stable_prior["targets"]} and plan["donors"]==stable_prior["donors"]
                and len(people)==len(plan["targets"])==56 and sum(q["late"] for q in plan["targets"])==28,
                "Stable-control cohort or external training set differs")
    bank=donors_from_bytes(repo,cache,plan["donors"],ledger["donors"])
    rates=defaultdict(list)
    totals=Counter()
    seen=set()
    scales=dict(post=1,pre=1,word_post=2,word_pre=2,onset=8)
    if stable:
        scales=dict(post=1,pre=1,raw_post=1,raw_pre=1,onset=8)
    directions=defaultdict(Counter)
    error=0.
    comparisons=0
    for group in ledger["targets"]:
        p=group["person"]
        sources={int(s):source(repo,cache,r,p,int(s)) for s,r in group["receipts"].items()}
        acc=Counter()
        count=0
        for row in group["rows"]:
            i=row["index"]
            require(i not in seen,"Duplicate question")
            seen.add(i)
            q=plan["targets"][i]
            require(q["person"]==p and q["sessions"][0]<q["sessions"][1],"Visit-pair identity mismatch")
            sides=[]
            for s,coords in zip(q["sessions"],q["slots"]):
                require(coords[0][0]!=coords[1][0],"Test words share a list")
                sides.append(reconstruct(sources[s],coords))
            obs=[x[0] for x in sides]
            require([o[:-1] for o in obs[0]]==[o[:-1] for o in obs[1]],"Test word, position, duration or word pool differs")
            require([o[0] for o in obs[0]]==q["words"],"Different target words")
            labels=np.array([[o[-1] for o in v] for v in obs])
            if stable:
                different=np.flatnonzero(labels[0]!=labels[1])
                require(set(labels.flat)<={0,1} and len(different)==1 and different[0]==q["target"],
                        "Target/control labels disagree")
                j=int(different[0])
                require(q["late"]==labels[1,j] and q["stable"]==labels[0,1-j],"Target direction or stable type differs")
            else:
                require(sorted(labels[0])==[0,1] and np.array_equal(1-labels[0],labels[1])
                        and q["answers"]==labels[1].tolist(),"Incorrect oral-report assignment")
            shared=sorted(sides[0][2].keys() & sides[1][2].keys())
            if len(shared)<4:
                require(row["status"]=="insufficient_common_electrodes","Wrong exclusion")
                continue
            words=set(q["words"])
            lists=sides[0][1] | sides[1][1]
            retained=[]
            contributing=set()
            for donor,groups in bank.items():
                for targets,vocab,features in groups:
                    if targets.isdisjoint(lists) and vocab.isdisjoint(words):
                        retained.extend(features)
                        contributing.add(donor)
            if len(contributing)<10 or len(retained)<20:
                require(row["status"]=="insufficient_training","Wrong training-size exclusion")
                continue
            require(row["status"]=="usable" and row["channels"]==len(shared) and row["training_people"]==len(contributing)
                    and row["training_pairs"]==len(retained),"Test coverage or fitting sample differs")
            x=np.stack(retained)
            y=np.concatenate([percentiles(side[2],shared) for side in sides])
            together=x.reshape(-1,2,3,5)
            scores=np.column_stack([fitted(x[:,0,1],x[:,1,1],y[:,1]),fitted(x[:,0,0],x[:,1,0],y[:,0]),
                                    fitted(together[:,0],together[:,1],y)]).reshape(2,2,4)
            error=max(error,float(np.max(abs(scores-row["scores"]))))
            require(error<1e-8,"Raw EDF replay differs")
            comparisons+=scores.size
            for col,k in enumerate(("post","pre")):
                if stable:
                    reported=int(labels[1,j])
                    other=1-reported
                    target=scores[reported,j,col]-scores[other,j,col]
                    offset=scores[reported,1-j,col]-scores[other,1-j,col]
                    success=float(hits(target-offset))
                    acc[k]+=success
                    acc["raw_"+k]+=float(hits(target))
                    if k=="post":
                        d=directions["late" if reported else "early"]
                        d.update(people=1,correct=success)
                else:
                    margins=(scores[1,:,col]-scores[0,:,col])*(labels[1]*2-1)
                    acc[k]+=float(hits(margins.sum()))
                    acc["word_"+k]+=float(hits(margins).sum())
            acc["onset"]+=float(hits(-scores[:,:,2]).sum()+hits(scores[:,:,3]).sum())
            count+=1
        if count:
            totals.update(acc)
            for k,v in acc.items():
                rates[k].append(v/(scales[k]*count))
    require(seen==set(range(len(plan["targets"]))) and len(rates["post"])==result["people"],"Missing questions or people")
    for k,v in rates.items():
        m=result["methods"][k]
        require(totals[k]==m["credit"] and abs(np.mean(v)-m["mean"])<1e-12,"Accuracy mismatch")
        rng=np.random.default_rng(7803)
        interval=np.percentile(np.mean(rng.choice(v,size=(20000,len(v)),replace=True),axis=1),[2.5,97.5])
        require(np.allclose(interval,m["interval"],atol=1e-12,rtol=0),"Participant interval differs")
    if stable:
        require(directions==result["directions"] and result["majority_direction"]==
                max(d["people"] for d in directions.values())/result["people"],"Direction breakdown differs")
    passed=len(rates["post"])>=20
    for k,control in (("chance",.5),("pre",rates["pre"])):
        delta=np.array(rates["post"])-control
        w,l=int((delta>0).sum()),int((delta<0).sum())
        pv=binomtest(w,w+l,alternative="greater").pvalue if w+l else 1.
        require((w,l,pv)==tuple(result["comparisons"][k][j] for j in ("wins","losses","p")),"Sign test differs")
        passed=passed and delta.mean()>0 and pv<=.05
    require(passed==result["gate"] and result["visit_pairs"]*16==comparisons,"Final gate or denominator differs")
    return dict(donors=len(bank),people=result["people"],visit_pairs=result["visit_pairs"],
                decision_scores_checked=comparisons,max_absolute_error=error,credit=dict(totals))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("fr_repo","rep_repo","cache","plan","ledger","result"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--stable-after",type=Path,help="Previous, nonoverlapping target plan for the stable-control test")
    a=parser.parse_args()
    args=[json.loads(path.read_bytes()) for path in (a.plan,a.ledger,a.result)]
    prior=None
    if a.stable_after is not None:
        from tools.fr_onset import verified
        from tools.fr_order_neural import DOCS
        prior=verified(a.stable_after,DOCS/"fr-same-word-report-plan.json","plan_sha256")
    print(json.dumps(audit(a.fr_repo,a.rep_repo,a.cache,*args,stable_prior=prior),sort_keys=True,indent=2))
