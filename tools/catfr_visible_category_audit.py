"""Verify the visual category control against the event logs and raw EDF receipts."""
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
from tools.fr_order import git
from tools.repfr_report_audit import fitted
from tools.repfr_state_audit import profile
from tools.repfr_word_audit import load_session, require

ANIMALS = {"BIRDS","ZOO","FARMANIMALS","INSECTS","OCEANANIMALS"}
TOOLS = {"KITCHENTOOLS","TOOLS"}


def replay_record(repo,cache,q,row,lexicon,expected_side):
    receipt=row["receipt"]
    p,s=q["person"],q["session"]
    stem=f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-catFR1"
    require((p,s)==(row["person"],row["session"]) and receipt["spec"]["path"]==stem+"_acq-bipolar_ieeg.edf","Source identity differs")
    native,fs,channels,bounds,read=load_session(repo,cache,REV,receipt)
    text=git(repo,"show",REV+":"+stem+"_events.tsv").decode("utf-8-sig")
    study=defaultdict(dict)
    for e in csv.DictReader(io.StringIO(text),delimiter="\t"):
        if e["trial_type"]=="WORD" and int(e["list"])>0:
            study[int(e["list"])][int(e["serialpos"])]=e
    obs=[]
    anchors=[]
    require(len(q["slots"])==2 and q["slots"][0][0]!=q["slots"][1][0],"Missing or shared list")
    seqs=[]
    for n,k in q["slots"]:
        rs=study[n]
        seq=[rs[i]["item_name"].strip().upper() for i in range(1,13)]
        cats=[rs[i]["category"].upper() for i in range(1,13)]
        require(set(rs)==set(range(1,13)) and len(set(seq))==12 and sorted(Counter(cats).values())==[4,4,4]
                and all(w in lexicon[c] for w,c in zip(seq,cats)),"Invalid recorded category layout")
        require(all(Path(e["stim_file"]).name=="wordpool_categorized_EN.txt" for e in rs.values()),"Unexpected language")
        seqs.append(seq)
        first=native[n][1]
        require(all(val[1]>=0 and abs((val[1]-first[1])/fs-(val[2]-first[2]))<=.1
                    for val in native[n].values()),"Sample clock drift")
        word,sample,t,duration=native[n][k+1]
        require(k>0 and duration>=.675 and native[n][k][3]>0 and t-native[n][k][2]-native[n][k][3]>=.575
                and (k==11 or native[n][k+2][2]-t>=.675),"Invalid pre/post window")
        c=cats[k]
        require(c in ANIMALS|TOOLS and cats[k-1] not in ANIMALS|TOOLS and word in expected_side,"Invalid class transition or word split")
        obs.append((word,k,duration,t,c in TOOLS))
        anchors.append(sample)
    require(seqs[0]!=seqs[1] and [o[0] for o in obs]==q["words"] and [o[4] for o in obs].count(True)==1,"Invalid pairing")
    tool=next(i for i,o in enumerate(obs) if o[4])
    require(tool==q["tool"] and (obs[tool][3]>obs[1-tool][3])==q["tool_later"],"Incorrect held answer or chronology")
    require(obs[0][1:3]==obs[1][1:3] and len(obs[0][0])==len(obs[1][0]),"Presentation/length mismatch")
    waves=[]
    for ch in channels:
        x=np.array([[read(ch,sample+round(offset*fs),round(.5*fs)) for offset in (-.55,.15)] for sample in anchors],float)
        lo,hi=bounds[ch]
        if np.any(x.max(-1)==x.min(-1)) or np.any(((x<=lo)|(x>=hi)).mean(-1)>.01):
            continue
        waves.append(profile(x,fs))
    if len(waves)<4:
        require(row["status"]=="insufficient_good_electrodes","Incorrect quality exclusion")
        return None,0.
    require(row["channels"]==len(waves) and row["status"] in ("usable","insufficient_training_people"),"Channel coverage mismatch")
    x=np.stack([np.percentile(waves,pc,axis=0) for pc in (25,50,75)],axis=2)
    err=float(np.max(abs(x-row["features"])))
    require(err<1e-8,"Raw signal features differ")
    return x,err


def hits(v):
    return np.where(abs(v)<=1e-10,.5,v>0)


def audit(repo,cache,plan,ledger,result,earlier,stable,recall):
    lex=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    dictionary=defaultdict(set)
    for c in ANIMALS|TOOLS:
        def sortkey(w):
            raw=json.dumps(["exo-catfr-visible-category-v1","word",c,w],separators=(",",":")).encode()
            return hashlib.sha256(raw).digest()
        words=sorted(lex[c],key=sortkey)
        for i,w in enumerate(words):
            dictionary["train" if i<len(words)//2 else "test"].add(w)
    oldq=[q for qs in recall["donors"].values() for q in qs]+[q for pair in recall["pairs"] for q in pair]
    oldpeople=set(earlier["donors"]) | {q["person"] for group in (earlier,stable) for q in group["targets"]} | {q["person"] for q in oldq}
    oldlists={(q["person"],q["session"],q["list"]) for q in oldq}
    use={side:{q["person"] for q in qs} for side,qs in plan.items()}
    vocab={side:{w for q in qs for w in q["words"]} for side,qs in plan.items()}
    require(use["test"].isdisjoint(use["train"]|oldpeople) and vocab["test"].isdisjoint(vocab["train"]),"Training/test leakage")
    bank={}
    ferr=serr=0.
    for side,qs in plan.items():
        require(len(qs)==len(use[side])==len(ledger[side]) and 2*sum(q["tool_later"] for q in qs)==len(qs),"Plan balance differs")
        for q,row in zip(qs,ledger[side]):
            require(all((q["person"],q["session"],n) not in oldlists for n,k in q["slots"]),"Previous pilot list reused")
            x,diff=replay_record(repo,cache,q,row,lex,dictionary[side])
            if x is not None:
                bank[q["person"]]=x
            ferr=max(ferr,diff)
    train=[q for q in plan["train"] if q["person"] in bank]
    a,b=[np.stack([bank[q["person"]][q["tool"] if which else 1-q["tool"]] for q in train]) for which in (False,True)]
    before=np.concatenate((a[:,0],b[:,0]))
    after=np.concatenate((a[:,1],b[:,1]))
    rates=defaultdict(list)
    timing=defaultdict(list)
    for q,row in zip(plan["test"],ledger["test"]):
        if row["status"]!="usable":
            continue
        y=bank[q["person"]]
        x=np.column_stack((fitted(a[:,1],b[:,1],y[:,1]),fitted(a[:,0],b[:,0],y[:,0]),fitted(before,after,y)))
        serr=max(serr,float(np.max(abs(x-row["scores"]))))
        tool=q["tool"]
        for j,k in enumerate(("post","pre")):
            z=x[:,j]
            animal_hit=float(hits(-z[1-tool]))
            tool_hit=float(hits(z[tool]))
            rates[k].append((animal_hit+tool_hit)/2)
            rates["paired_"+k].append(float(hits(z[tool]-z[1-tool])))
            if j==0:
                rates["animal"].append(animal_hit)
                rates["tool"].append(tool_hit)
                timing[str(q["tool_later"])].append(rates["paired_post"][-1])
        rates["onset"].append(float(hits(-x[:,2]).sum()+hits(x[:,3]).sum())/4)
    require(serr<1e-8,"Raw score replay differs")
    n=len(rates["post"])
    require(result["training_people"]==len(train) and result["people"]==n,"Incorrect denominators")
    for k,v in rates.items():
        scale=4 if k=="onset" else 2 if k in ("pre","post") else 1
        m=result["methods"][k]
        draws=np.random.default_rng(7803).choice(v,size=(20000,n),replace=True).mean(axis=1)
        bounds=np.percentile(draws,[2.5,97.5])
        require(m["credit"]==sum(v)*scale and m["decisions"]==n*scale and abs(m["mean"]-np.mean(v))<1e-12 and
                np.allclose(bounds,m["interval"],rtol=0,atol=1e-12),"Accuracy or interval differs")
    require(result["paired_by_tool_timing"]=={k:dict(people=len(v),credit=sum(v)) for k,v in timing.items()},"Timing strata differ")
    passed=n>=20
    for k,d in (("chance",np.array(rates["post"])-.5),("pre",np.array(rates["post"])-rates["pre"]),
                ("paired_chance",np.array(rates["paired_post"])-.5)):
        w,l=int((d>0).sum()),int((d<0).sum())
        pv=binomtest(w,w+l,alternative="greater").pvalue if w+l else 1.
        require((w,l,pv)==tuple(result["comparisons"][k][s] for s in ("wins","losses","p")),"Sign test differs")
        passed=passed and d.mean()>0 and pv<=.05
    require(passed==result["gate"],"Gate differs")
    return dict(training_people=len(train),test_people=n,word_presentations=2*len(bank),test_scores=8*n,
                max_feature_difference=ferr,max_score_difference=serr,post_correct=sum(rates["post"])*2,
                pre_correct=sum(rates["pre"])*2,paired_correct=sum(rates["paired_post"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","plan","ledger","result","root"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    inputs=[json.loads(f.read_bytes()) for f in (args.plan,args.ledger,args.result,args.root/"fr-same-word-report/plan.json",
                                                args.root/"fr-stable-control/plan.json",args.root/"catfr-first-category/plan.json")]
    print(json.dumps(audit(args.repo,args.cache,*inputs),sort_keys=True,indent=2))
