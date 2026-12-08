"""Independently reconstruct both reference thresholds and every held-word decision from EDF receipts."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.catfr_first_category import REV
from tools.catfr_personal_calibration import SOURCES, previous_people, repo_path
from tools.catfr_visible_category_audit import ANIMALS, TOOLS
from tools.fr_onset import verified
from tools.fr_order import git
from tools.fr_order_neural import DOCS
from tools.repfr_report_audit import fitted
from tools.repfr_state_audit import profile
from tools.repfr_word_audit import load_session, require


def hit(margin):
    return .5 if abs(margin)<=1e-10 else float(margin>0)


def replay(root,cache,q,row,lexicon,groups):
    task,p,s=q["task"],q["person"],q["session"]
    repo=repo_path(root,task)
    ds,rev,_,pool=SOURCES[task]
    receipt=row["receipt"]
    base=f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-{task}"
    require(receipt["spec"]["path"]==base+"_acq-bipolar_ieeg.edf" and receipt["spec"]["dataset"]==ds,"EDF identity differs")
    native,fs,channels,bounds,read=load_session(repo,cache,rev,receipt)
    events=list(csv.DictReader(io.StringIO(git(repo,"show",rev+":"+base+"_events.tsv").decode("utf-8-sig")),delimiter="\t"))
    lists=defaultdict(list)
    all_times=defaultdict(list)
    for r in events:
        n=int(r["list"])
        lists[n].append(r)
        if n>0 and r["trial_type"]=="WORD":
            all_times[r["item_name"].strip().upper()].append(float(r["onset"]))
    sample=[]
    spans=[]
    terms=[]
    sequences=set()
    for i,pair in enumerate(q["slots"]):
        obs=[]
        for n,k in pair:
            block=native[n]
            order=sorted((r for r in lists[n] if r["trial_type"]=="WORD"),key=lambda e:int(e["serialpos"]))
            require([int(e["serialpos"]) for e in order]==list(range(1,13)) and all(
                    Path(e["stim_file"]).name==pool for e in order),"Invalid study record")
            names=tuple(e["item_name"].strip().upper() for e in order)
            cats=[e["category"].upper() for e in order]
            require(len(set(names))==12 and sorted(Counter(cats).values())==[4,4,4] and
                    all(w in lexicon[c] for w,c in zip(names,cats)),"Invalid dictionary or list")
            sequences.add(names)
            if task!="catFR1":
                require(all(e["stimulation"]=="0" and e["stim_list"]=="0" for e in order)
                        and all(e["trial_type"] not in ("STIM_ON","STIM_OFF") and e["stimulation"]!="1" for e in lists[n]),
                        "Stimulation annotation in source list")
            word,anchor,t,d=block[k+1]
            require(all(abs((v[1]-block[1][1])/fs-(v[2]-block[1][2]))<=.1 for v in block.values()),"Clock mismatch")
            require(k>0 and cats[k-1] not in ANIMALS|TOOLS and d>=.675 and block[k][3]>0
                    and t-block[k][2]-block[k][3]>=.575 and (k==11 or block[k+2][2]-t>=.675),"Unclean signal window")
            require(cats[k] in ANIMALS|TOOLS and groups[word]==("test" if i else "train"),"Wrong word partition")
            if i:
                require(t==min(all_times[word]),"Test word had an earlier formal presentation")
            obs.append((word,cats[k] in TOOLS,k,d))
            spans.append((block[1][2],block[12][2]+block[12][3]))
            sample.append(anchor)
        require([o[0] for o in obs]==q["words"][i] and [o[1] for o in obs].count(True)==1 and
                obs[q["tool"][i]][1] and obs[0][3]==obs[1][3],"Invalid matched words or answer")
        matched=obs[0][2]==obs[1][2] and len(obs[0][0])==len(obs[1][0])
        require(matched if i else matched==q["strict"],"Wrong matching stratum")
        terms.extend(o[0] for o in obs)
    require(len(set(terms))==len(sequences)==4 and max(b for _,b in spans[:2])<min(a for a,_ in spans[2:]),
            "Reference and test overlap")
    feats=[[],[],[],[]]
    for ch in channels:
        spectra=[]
        for anchor in sample:
            x=np.array([read(ch,anchor+round(t*fs),round(.5*fs)) for t in (-.55,.15)],float)
            lo,hi=bounds[ch]
            good=np.all(x.max(-1)>x.min(-1)) and np.all(((x<=lo)|(x>=hi)).mean(-1)<=.01)
            spectra.append(profile(x,fs) if good else None)
        if any(v is None for v in spectra[:2]):
            continue
        for j,v in enumerate(spectra):
            if v is not None:
                feats[j].append(v)
    require(row["channels"]==[len(feats[i]) for i in (0,2,3)] and all(len(f)>=4 for f in feats),"Electrode mask differs")
    return np.stack([np.stack([np.percentile(f,qt,axis=0) for qt in (25,50,75)],axis=1) for f in feats])


def audit(root,cache,plan,ledger,result):
    lex=json.loads(git(repo_path(root,"catFR1"),"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    groups={}
    for c in ANIMALS|TOOLS:
        def h(w):
            return hashlib.sha256(json.dumps(["exo-catfr-visible-category-v1","word",c,w],separators=(",",":")).encode()).digest()
        ordered=sorted(lex[c],key=h)
        groups.update({w:"train" if j<len(ordered)//2 else "test" for j,w in enumerate(ordered)})
    folder=root/"catfr-visible-category"
    old=verified(folder/"plan.json",DOCS/"catfr-visible-category-plan.json","plan_sha256")["train"]
    donors=verified(folder/"ledger.json",DOCS/"catfr-visible-category-features.json","ledger_sha256")["train"]
    a,b=[np.stack([np.asarray(r["features"])[q["tool"] if tool else 1-q["tool"]]
                   for r,q in zip(donors,old) if r["status"]=="usable"]) for tool in (False,True)]
    require(len(a)==len(b)==66 and len(plan)==len(ledger),"Frozen fit or ledger incomplete")
    people={q["person"] for q in plan}
    require(len(people)==len(plan) and people.isdisjoint(previous_people(root)),"Identity overlap")
    rates={"strict":defaultdict(list),"exploratory":defaultdict(list)}
    n=checked=0
    error=0.
    for q,row in zip(plan,ledger):
        require(all(q[k]==row[k] for k in ("task","person","session")),"Question order differs")
        if row["status"]!="usable":
            continue
        y=replay(root,cache,q,row,lex,groups)
        scores=np.stack([fitted(a[:,j],b[:,j],y[:,j]) for j in (1,0)],axis=1)
        error=max(error,float(np.max(abs(scores-row["scores"]))))
        t=q["tool"][1]
        m=rates["strict" if q["strict"] else "exploratory"]
        for j,k in enumerate(("post","pre")):
            threshold=(scores[0,j]+scores[1,j])/2
            targets=scores[2:,j]
            for suffix,offset in (("personal",threshold),("fixed",0.)):
                m[k+"_"+suffix].append((hit(targets[t]-offset)+hit(offset-targets[1-t]))/2)
            m[k+"_pair"].append(hit(targets[t]-targets[1-t]))
        n+=1
        checked+=scores.size
    require(error<1e-8,"Decision scores differ")
    audit_counts={}
    for name,m in rates.items():
        res=result[name]
        size=len(m["post_personal"])
        require(size==res["people"],"Wrong stratum coverage")
        if not size:
            require(not res["gate"],"Empty stratum passed")
            continue
        for k,v in m.items():
            scale=1 if k.endswith("_pair") else 2
            met=res["methods"][k]
            require((sum(v)*scale,size*scale)==(met["credit"],met["decisions"]),"Incorrect score")
        passed=size>=20
        for k,base in (("gain",m["post_fixed"]),("chance",.5),("pre",m["pre_personal"])):
            delta=np.asarray(m["post_personal"])-base
            wins,losses=int((delta>0).sum()),int((delta<0).sum())
            prob=binomtest(wins,wins+losses,alternative="greater").pvalue if wins+losses else 1.
            require((wins,losses,prob)==tuple(res["comparisons"][k][j] for j in ("wins","losses","p")),"Incorrect paired test")
            passed=passed and delta.mean()>0 and prob<=.05
        require(res["gate"]==passed,"Incorrect gate")
        audit_counts[name]=dict(fixed=sum(m["post_fixed"])*2,personal=sum(m["post_personal"])*2,decisions=2*size)
    return dict(people=n,raw_presentations=4*n,decision_scores_checked=checked,max_score_error=error,post=audit_counts)


def audit_ranking(root,cache,plan,ledger,result):
    from tools.catfr_visible_category_audit import audit as replay_visual
    def prior(folder):
        return verified(root/folder/"plan.json",DOCS/(folder+"-plan.json"),"plan_sha256")
    original=prior("catfr-visible-category")
    earlier,stable,recall=(prior(s) for s in ("fr-same-word-report","fr-stable-control","catfr-first-category"))
    calibrated=prior("catfr-personal-calibration")
    used=previous_people(root)|{q["person"] for q in calibrated}
    require(plan["train"]==original["train"] and all(q["person"] not in used for q in plan["test"]),"Ranking cohort contamination")
    repo=repo_path(root,"catFR1")
    report=replay_visual(repo,cache,plan,ledger,result,earlier,stable,recall)
    diffs=[]
    for q,r in zip(plan["test"],ledger["test"]):
        p,s=q["person"],q["session"]
        path=f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-catFR1_events.tsv"
        events=csv.DictReader(io.StringIO(git(repo,"show",REV+":"+path).decode("utf-8-sig")),delimiter="\t")
        first={}
        for e in events:
            if e["trial_type"]=="WORD" and int(e["list"])>0:
                w=e["item_name"].strip().upper()
                candidate=(float(e["onset"]),int(e["list"]),int(e["serialpos"])-1)
                if w not in first or candidate<first[w]:
                    first[w]=candidate
        require(all(first[w][1:]==tuple(slot) for w,slot in zip(q["words"],q["slots"])),"Earlier target exposure")
        if r["status"]=="usable":
            t=q["tool"]
            x=np.array(r["scores"])
            diffs.append(hit(x[t,0]-x[1-t,0])-hit(x[t,1]-x[1-t,1]))
    gain=sum(v>0 for v in diffs)
    loss=sum(v<0 for v in diffs)
    pv=binomtest(gain,gain+loss,alternative="greater").pvalue if gain+loss else 1.
    require((gain,loss,pv)==tuple(result["paired_post_vs_pre"][k] for k in ("wins","losses","p")),"Different paired pre comparison")
    c=result["comparisons"]["paired_chance"]
    passed=len(diffs)>=20 and sum(diffs)>0 and pv<=.05 and c["p"]<=.05 and c["difference"]>0
    require(passed==result["ranking_gate"],"Different ranking gate")
    report.update(paired_pre_correct=result["methods"]["paired_pre"]["credit"],improved=gain,worsened=loss)
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("root","cache","plan","ledger","result"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--ranking",action="store_true")
    args=parser.parse_args()
    files=[json.loads(f.read_bytes()) for f in (args.plan,args.ledger,args.result)]
    run=audit_ranking if args.ranking else audit
    print(json.dumps(run(args.root,args.cache,*files),sort_keys=True,indent=2))
