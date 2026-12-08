"""Independently replay catFR1 first-utterance labels, spectra and paired predictions."""
import argparse
import csv
import io
import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.catfr_first_category import REV
from tools.fr_order import git
from tools.repfr_report_audit import fitted
from tools.repfr_state_audit import profile
from tools.repfr_word_audit import load_session, require


def credit(margin):
    return .5 if abs(margin)<=1e-10 else float(margin>0)


def read_visit(repo,cache,record,expected,lexicon):
    receipt=record["receipt"]
    native,fs,channels,limits,read=load_session(repo,cache,REV,receipt)
    stem=receipt["spec"]["path"].removesuffix("_acq-bipolar_ieeg.edf")
    text=git(repo,"show",REV+":"+stem+"_events.tsv").decode("utf-8-sig")
    events=list(csv.DictReader(io.StringIO(text),delimiter="\t"))
    bank={}
    error=0.
    for row in record["rows"]:
        p,s,n=(row[k] for k in ("person","session","list"))
        require(stem==f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-catFR1","EDF identity mismatch")
        q=expected[p,s,n]
        rows=[e for e in events if int(e["list"])==n]
        study=sorted((e for e in rows if e["trial_type"]=="WORD"),key=lambda e:int(e["serialpos"]))
        words=[e["item_name"].strip().upper() for e in study]
        require(words==q["words"] and len(set(words))==12,"Incorrect study list")
        categories=[e["category"].upper() for e in study]
        require(all(w in lexicon[c] for w,c in zip(words,categories)),"Dictionary mismatch")
        animals={"BIRDS","ZOO","FARMANIMALS","INSECTS","OCEANANIMALS"}
        layout="".join("A" if c in animals else "T" if c in {"TOOLS","KITCHENTOOLS"} else "X" for c in categories)
        require(layout==q["layout"] and sorted(Counter(layout).values())==[4,4,4],"Category positions differ")
        voices=sorted((e for e in rows if e["trial_type"].startswith("REC_WORD")),key=lambda e:float(e["onset"]))
        v=voices[0]
        require(v["trial_type"]=="REC_WORD" and v["item_name"].strip().upper()==q["spoken"]
                and (len(voices)==1 or float(v["onset"])<float(voices[1]["onset"])),"Incorrect first vocalization")
        slot=words.index(q["spoken"])
        require(layout[slot] in "AT" and int(layout[slot]=="T")==q["tool"] and
                v["category"].upper()==categories[slot],"Oral category differs")
        begin,=[e for e in rows if e["trial_type"]=="REC_START"]
        end,=[e for e in rows if e["trial_type"]=="REC_END"]
        delay=float(v["onset"])-float(begin["onset"])
        anchor=int(v["sample"])
        require(delay>=1.5 and abs(delay-q["delay"])<=.000001 and abs(float(v["response_time"])-delay)<=.1 and
                anchor==q["sample"] and float(voices[-1]["onset"])<=float(end["onset"]),"Speech timing mismatch")
        require(all(abs((int(e["sample"])-native[n][1][1])/fs-(float(e["onset"])-native[n][1][2]))<=.1
                    for e in study+[v,begin,end]),"Clock mismatch")
        spectra=[]
        for ch in channels:
            x=np.asarray([read(ch,anchor-round(t*fs),round(.5*fs)) for t in (1.25,.75)],dtype=float)
            lo,hi=limits[ch]
            if np.any(x.min(-1)==x.max(-1)) or np.any(((x<=lo)|(x>=hi)).mean(-1)>.01):
                continue
            spectra.append(profile(x,fs))
        if len(spectra)<4:
            require(row["status"]=="insufficient_good_electrodes","Excluded channel count differs")
            continue
        features=np.stack([np.percentile(spectra,pc,axis=0) for pc in (25,50,75)],axis=1)
        require(row["status"]=="usable" and len(spectra)==row["channels"],"Accepted channel count differs")
        error=max(error,float(np.max(abs(features-row["features"]))))
        bank[p,s,n]=features
    return bank,error


def audit(repo,cache,plan,ledger,result,previous,control):
    donors=plan["donors"]
    pairs=plan["pairs"]
    people=[q["person"] for pair in pairs for q in pair]
    previous_people={q["person"] for study in (previous,control) for q in study["targets"]} | set(previous["donors"])
    require(len(set(people))==len(people) and set(people).isdisjoint(previous_people|set(donors)),"Test cohort contamination")
    def key(q):
        return tuple(q[k] for k in ("person","session","list"))
    all_q=[q for qs in donors.values() for q in qs]+[q for pair in pairs for q in pair]
    expected={key(q):q for q in all_q}
    rows=[key(r) for visit in ledger["records"] for r in visit["rows"]]
    require(len(expected)==len(all_q)==len(rows) and set(rows)==expected.keys(),"Event ledger mismatch")
    lexicon=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    bank={}
    feature_error=score_error=0.
    for record in ledger["records"]:
        features,diff=read_visit(repo,cache,record,expected,lexicon)
        bank.update(features)
        feature_error=max(feature_error,diff)
    measures={k:[] for k in ("late","early","latency","individual_late")}
    require(len(ledger["predictions"])==len(pairs),"Predictions missing")
    for pair,row in zip(pairs,ledger["predictions"]):
        require(pair[0]["layout"]==pair[1]["layout"] and abs(pair[0]["delay"]-pair[1]["delay"])<=1 and
                {q["tool"] for q in pair}=={0,1},"Test matching mismatch")
        forbidden=set(pair[0]["words"]+pair[1]["words"])
        train=[]
        for p,qs in donors.items():
            require([q["tool"] for q in qs]==[0,1] and all(q["person"]==p for q in qs),"Training imbalance")
            if not any(q["spoken"] in forbidden or key(q) not in bank for q in qs):
                train.append(qs)
        require(len(train)==row["donors"],"Training vocabulary exclusion differs")
        if any(key(q) not in bank for q in pair) or len(train)<4:
            require(row["status"]!="usable","Unexpected coverage")
            continue
        y=np.stack([bank[key(q)] for q in pair])
        a,b=[np.stack([bank[key(qs[i])] for qs in train]) for i in range(2)]
        times=[np.log1p([qs[i]["delay"] for qs in train]).reshape(-1,1,1) for i in range(2)]
        delays=np.log1p([q["delay"] for q in pair]).reshape(2,1,1)
        scores=np.column_stack([fitted(a[:,1],b[:,1],y[:,1]),fitted(a[:,0],b[:,0],y[:,0]),fitted(*times,delays)])
        score_error=max(score_error,float(np.max(abs(scores-row["scores"]))))
        pos=next(i for i,q in enumerate(pair) if q["tool"])
        for col,k in enumerate(("late","early","latency")):
            measures[k].append(credit(scores[pos,col]-scores[1-pos,col]))
        measures["individual_late"].append((credit(scores[pos,0])+credit(-scores[1-pos,0]))/2)
    require(max(feature_error,score_error)<1e-8,"Independent raw reconstruction differs")
    n=len(measures["late"])
    require(n==result["dyads"] and 2*n==result["people"],"Test denominator differs")
    amounts={}
    for k,v in measures.items():
        m=result["methods"][k]
        scale=2 if k=="individual_late" else 1
        amounts[k]=sum(v)*scale
        require(amounts[k]==m["credit"] and len(v)*scale==m["decisions"] and
                abs(np.mean(v)-m["mean"])<1e-12,"Classification result differs")
    good=n>=20
    for k,v in (("chance",.5),("early",measures["early"]),("latency",measures["latency"])):
        d=np.array(measures["late"])-v
        w,l=int((d>0).sum()),int((d<0).sum())
        pv=binomtest(w,w+l,alternative="greater").pvalue if w+l else 1.
        require((w,l,pv)==tuple(result["comparisons"][k][s] for s in ("wins","losses","p")),"Sign test differs")
        good=good and d.mean()>0 and pv<=.05
    require(good==result["gate"],"Different gate")
    return dict(people=2*n,dyads=n,events_checked=len(bank),scores_checked=6*n,credit=amounts,
                max_feature_error=feature_error,max_score_error=score_error)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","plan","ledger","result","previous","control"):
        parser.add_argument(name,type=Path)
    a=parser.parse_args()
    inputs=[json.loads(path.read_bytes()) for path in (a.plan,a.ledger,a.result,a.previous,a.control)]
    print(json.dumps(audit(a.repo,a.cache,*inputs),sort_keys=True,indent=2))
