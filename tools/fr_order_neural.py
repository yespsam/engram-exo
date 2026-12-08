"""Extract and evaluate pre-vocal intracranial EEG on the locked FR1 within-person pairs."""
import argparse
import csv
import io
import json
import math
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from scipy.stats import binomtest

from tools.fr_neural_wave import ANNEX_REV, EpochReader, RangeReader, Unusable, blob_index, raw_spec
from tools.fr_order import REV, digest, git, json_bytes
from tools.pal_report import power_change


DOCS = Path(__file__).resolve().parents[1] / "docs"


def split(person):
    return "development" if int(digest(("exo-fr-neural-v1/"+person).encode())[:2],16)%3 == 0 else "held"


def table(repo, tree, path):
    return git(repo, "cat-file", "blob", tree[path]).decode("utf-8-sig")


def events_for(rows, n, a, b):
    block = [r for r in rows if r["list"] == str(n)]
    study = sorted((r for r in block if r["trial_type"] == "WORD"), key=lambda r:int(r["serialpos"]))
    start, stop = [next(r for r in block if r["trial_type"] == kind) for kind in ("REC_START","REC_END")]
    vocal = [r for r in block if r["trial_type"].startswith("REC_WORD")
             and float(start["onset"]) <= float(r["onset"]) <= float(stop["onset"])]
    firsts = [min((r for r in vocal if r["trial_type"]=="REC_WORD" and r["item_name"].strip().upper()==w),
                  key=lambda r:float(r["onset"])) for w in (a,b)]
    targets = [r for r in study if r["item_name"].strip().upper() in (a,b)]
    if len(study)!=12 or len(targets)!=2 or firsts[0]["onset"]==firsts[1]["onset"]:
        raise ValueError("Behavioral trial differs from sealed experiment")
    voice = min(firsts,key=lambda r:float(r["onset"]))
    aligned = voice["item_name"].strip().upper()==targets[0]["item_name"].strip().upper()
    return study, targets, vocal, firsts, start, voice, aligned


def anchors(rows, events, fs):
    study, targets, vocal, firsts, start, voice, _ = events
    session_study = sorted((r for r in rows if r["trial_type"]=="WORD" and int(r["list"])>0
                            and int(r["sample"])>=0), key=lambda r:float(r["onset"]))
    if any(int(y["sample"])<=int(x["sample"]) and float(y["onset"])>float(x["onset"])
           for x,y in zip(session_study,session_study[1:])):
        raise Unusable("session_clock_reset")
    for r in [*study, start, *firsts]:
        if int(r["sample"])<0:
            raise Unusable("missing_sample")
        delta = (int(r["sample"])-int(study[0]["sample"]))/fs
        if abs(delta - (float(r["onset"])-float(study[0]["onset"]))) > .1:
            raise Unusable("sample_clock_mismatch")
    delay = float(voice["onset"])-float(start["onset"])
    if any(abs(float(r["onset"])-float(start["onset"])-float(r["response_time"]))>.1 for r in firsts):
        raise Unusable("relative_clock_mismatch")
    if delay < 1.25 or int(voice["sample"])-int(start["sample"]) < round(1.25*fs):
        raise Unusable("too_early_in_recall")
    prior = [float(voice["onset"])-float(r["onset"]) for r in vocal if r is not voice]
    if any(0 <= gap <= 1.5 for gap in prior):
        raise Unusable("prior_or_simultaneous_vocal_onset")
    before = sum(gap>0 for gap in prior)
    return dict(behavior=[int(r["serialpos"]) for r in targets]+[round(math.log1p(delay),10),round(math.log1p(before),10)],
                first_voice=not before, samples=[int(r["sample"]) for r in [*targets,voice,study[0]]])


def cosine(x,y):
    ax, ay = x.ravel()-x.mean(), y.ravel()-y.mean()
    norm = np.sqrt(np.sum(ax*ax)*np.sum(ay*ay))
    if norm <= 1e-12 or not np.isfinite(norm):
        raise Unusable("flat_feature_vector")
    return float(np.sum(ax*ay)/norm)


def extract(epoch, fs, samples):
    masks, features = [], []
    for sample, offsets in zip(samples,[(-.65,.10),(-.65,.10),(-1.25,-.75),(-1.25,-.75)]):
        pre, post = epoch.windows(*(sample+round(x*fs) for x in offsets),round(.5*fs))
        for wave in (pre,post):
            clipped = (wave<=epoch.low[:,None]) | (wave>=epoch.high[:,None])
            masks.append((wave.max(axis=1)>wave.min(axis=1)) & (clipped.mean(axis=1)<=.01))
        features.append(power_change(pre.astype(float),post.astype(float),fs))
    mask = np.logical_and.reduce(masks)
    if mask.sum()<4:
        raise Unusable("too_few_quality_channels")
    early,late,voice,control = [arr[mask] for arr in features]
    return dict(neural=round(cosine(early,voice)-cosine(late,voice),10),
                control=round(cosine(early,control)-cosine(late,control),10),
                channels=int(mask.sum()), matched_channels=len(epoch.labels))


def prepare(repo, plan_path, cache, workers):
    behavioral = json.loads((DOCS/"fr-within-order-lock.json").read_text())
    plan = json.loads(plan_path.read_bytes())
    if digest(json_bytes(plan))!=behavioral["plan_sha256"]:
        raise ValueError("Incorrect behavioral plan")
    tree = blob_index(repo,REV)
    versions = {path.split("/")[-1]:blob for path,blob in blob_index(repo,ANNEX_REV).items()
                if path.endswith(".edf.log.rmet")}
    jobs = [(p,s,n,a,b) for p,(s1,n1,s2,n2,a,b,_) in sorted(plan["selected"].items())
            for s,n in [(s1,n1),(s2,n2)]]

    def one(job):
        person,s,n,a,b = job
        prefix=f"sub-{person}/ses-{s}/ieeg/sub-{person}_ses-{s}_task-FR1"
        edf_path=prefix+"_acq-bipolar_ieeg.edf"
        chan_path=prefix+"_acq-bipolar_channels.tsv"
        sidecar=prefix+"_acq-bipolar_ieeg.json"
        rows=list(csv.DictReader(io.StringIO(table(repo,tree,prefix+"_events.tsv")),delimiter="\t"))
        events=events_for(rows,n,a,b)
        result=dict(person=person,session=s,list=n,split=split(person),truth=int(events[-1]))
        try:
            if not all(k in tree for k in (edf_path,chan_path,sidecar)):
                raise Unusable("no_bipolar_source")
            info=json.loads(table(repo,tree,sidecar))
            fs=float(info["SamplingFrequency"])
            use=anchors(rows,events,fs)
            ch_rows=csv.DictReader(io.StringIO(table(repo,tree,chan_path)),delimiter="\t")
            channels={r["name"]:float(r["sampling_frequency"]) for r in ch_rows if r["type"] in ("ECOG","SEEG")
                      and r.get("status","").lower()!="bad" and r["reference"].lower()=="bipolar"}
            spec=raw_spec(repo,tree,versions,edf_path)
            reader=RangeReader(spec,cache)
            epoch=EpochReader(reader,channels,fs)
            result.update(extract(epoch,fs,use["samples"]),**use,fs=fs,spec=spec,parts=reader.parts)
        except Unusable as err:
            result["status"]=str(err)
        else:
            result["status"]="usable"
        return result
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one,jobs))


def seal(rows):
    counts=Counter(r["status"] for r in rows)
    usable=[r for r in rows if r["status"]=="usable"]
    splits = {}
    for group in ("development", "held"):
        subset = [r for r in usable if r["split"] == group]
        splits[group] = dict(records=len(subset), people=len({r["person"] for r in subset}),
                             conflicts=sum(not r["truth"] for r in subset),
                             first_voice=sum(r["first_voice"] for r in subset))
    dig=digest(json_bytes(rows))
    return dict(revision=REV,annex_revision=ANNEX_REV,ledger_sha256=dig,entered=len(rows),
                people=len({r["person"] for r in rows}),usable_people=len({r["person"] for r in usable}),
                exclusive_outcomes=dict(counts),
                cases_by_outcome={k:dict(people=len({r["person"] for r in rows if r["status"]==k}),
                                         conflicts=sum(not r["truth"] for r in rows if r["status"]==k))
                                  for k in sorted(counts)},
                splits=splits,
                range_count=sum(len(r["parts"]) for r in usable),
                bytes_in_ranges=sum(int(y)-int(x)+1 for r in usable for key in r["parts"]
                                    for x,y in [key.split("-")]))


def matrix(rows, feature):
    return np.asarray([r["behavior"]+([r[feature]] if feature else []) for r in rows],float)


def fit_predict(train,test,feature):
    x = matrix(train,feature)
    mu,sd=x.mean(axis=0),x.std(axis=0)
    def design(raw):
        scaled=np.clip((raw-mu)/np.where(sd>1e-10,sd,1),-5,5)
        return np.column_stack([np.ones(len(raw)),scaled])
    x=design(x)
    y=np.asarray([r["truth"] for r in train])
    people=Counter(r["person"] for r in train)
    weights=np.asarray([len(train)/(len(people)*people[r["person"]]) for r in train])
    def objective(beta):
        logits=x@beta
        loss=weights@(np.logaddexp(0,logits)-y*logits)+.5*(beta@beta)
        return loss,x.T@(weights*(expit(logits)-y))+beta
    fitted=minimize(objective,np.zeros(x.shape[1]),jac=True,method="L-BFGS-B",
                    options={"gtol":1e-10,"ftol":1e-14,"maxiter":1000})
    if not fitted.success:
        raise ValueError(fitted.message)
    return design(matrix(test,feature))@fitted.x


def credits(logits,truth):
    return np.where(abs(logits)<=1e-12,.5,((logits>0)==truth).astype(float))


def summary(rows, values):
    subjects=defaultdict(list)
    for r,v in zip(rows,values):
        subjects[r["person"]].append(float(v))
    return dict(n=len(rows),people=len(subjects),score=float(sum(values)),
                person_accuracy=float(np.mean([np.mean(v) for v in subjects.values()])) if subjects else None)


def evaluate(rows):
    train=[r for r in rows if r["split"]=="development" and r["status"]=="usable"]
    test=[r for r in rows if r["split"]=="held" and r["status"]=="usable"]
    if not train or not test:
        raise ValueError("Empty fixed split")
    truth=np.array([r["truth"] for r in test])
    scores={name:credits(fit_predict(train,test,feature),truth)
            for name,feature in [("behavior",None),("combined","neural"),("displaced","control")]}
    scores["always_earlier"]=truth
    scores["template_only"]=credits(np.array([r["neural"] for r in test]),truth)
    groups={}
    for label,mask in [("all",np.ones(len(test),bool)),("conflict",truth==0),
                       ("initial_voice",np.array([r["first_voice"] for r in test]))]:
        kept=[r for r,k in zip(test,mask) if k]
        groups[label]={k:summary(kept,s[mask]) for k,s in scores.items()}
    delta=defaultdict(list)
    for r,d in zip(test,scores["combined"]-scores["behavior"]):
        delta[r["person"]].append(float(d))
    means=[np.mean(v) for v in delta.values()]
    wins,losses=sum(bool(v>0) for v in means),sum(bool(v<0) for v in means)
    p=float(binomtest(wins,wins+losses,alternative="greater").pvalue) if wins+losses else 1.
    all_scores=groups["all"]
    base,comb,neg=[all_scores[k]["person_accuracy"] for k in ("behavior","combined","displaced")]
    conflict=groups["conflict"]
    passed=(len(delta)>=20 and comb>base and p<=.05 and comb>neg and conflict["combined"]["n"]>0
            and conflict["combined"]["person_accuracy"]>=conflict["behavior"]["person_accuracy"])
    return dict(held=groups,paired=dict(wins=wins,losses=losses,ties=len(delta)-wins-losses,
                mean_accuracy_difference=comb-base,one_sided_p=p),passes=passed)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    prep=commands.add_parser("prepare")
    for name in ("repo","plan","cache","ledger"):
        prep.add_argument(name,type=Path)
    prep.add_argument("--workers",type=int,default=8)
    score=commands.add_parser("score")
    score.add_argument("ledger",type=Path)
    score.add_argument("lock",type=Path)
    args=parser.parse_args()
    if args.command=="prepare":
        rows=prepare(args.repo,args.plan,args.cache,args.workers)
        result=seal(rows)
        args.ledger.write_bytes(json_bytes(rows))
    else:
        rows=json.loads(args.ledger.read_bytes())
        if seal(rows)!=json.loads(args.lock.read_bytes()):
            raise ValueError("Signal ledger differs from public seal")
        result=evaluate(rows)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
