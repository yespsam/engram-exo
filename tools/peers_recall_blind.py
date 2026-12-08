"""Fit two within-person first-recall models and seal their choices without the test key."""
import argparse
import csv
import io
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from scipy.optimize import brentq, minimize
from scipy.special import expit, logsumexp

from tools.fr_neural_wave import RangeReader, blob_index, raw_spec
from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.peers_personal_recall import REV
from tools.peers_recall_wave_check import ANNEX, read_window
from tools.repfr_word_audit import require

BANDS = ((4,8),(8,14),(14,30),(30,45))


def study_rows(raw):
    lines = raw.splitlines()
    header = lines[0].decode("utf-8-sig").split("\t")
    k = header.index("trial_type")
    # Project the event type before decoding any payload from a response row.
    keep = [line for line in lines[1:] if line.split(b"\t",k+1)[k] in (b"WORD",b"REC_START")]
    return list(csv.DictReader(io.StringIO(b"\n".join([lines[0],*keep]).decode("utf-8-sig")),delimiter="\t"))


def behavior_features(words,lag,median):
    positions = np.arange(24)
    first = np.exp(-positions/3)
    last = first[::-1]
    delay = np.clip(np.log(lag/median),-2,2)
    length = np.asarray([(len(w)-6)/3 for w in words])
    return np.column_stack((first,last,length,first*delay,last*delay))


def behavioral_fit(records):
    median = np.median([r["lag"] for r in records])
    x = np.stack([behavior_features(r["words"],r["lag"],median) for r in records])
    answers = np.asarray([r["known"] for r in records])
    observed = x[np.arange(len(x)),answers].sum(0)
    def objective(w):
        logits = x@w
        z = logsumexp(logits,axis=1)
        probabilities = np.exp(logits-z[:,None])
        return z.sum()-observed@w+w@w/2, (probabilities[:,:,None]*x).sum((0,1))-observed+w
    fit = minimize(objective,np.zeros(x.shape[-1]),jac=True,method="BFGS",options={"gtol":1e-8})
    require(np.linalg.norm(fit.jac)<1e-5,"Behavior model failed to converge")
    return median,fit.x


def behavior_gap(model,r):
    median,w = model
    x = behavior_features(r["words"],r["lag"],median)
    a,b = r["indices"]
    return float((x[b]-x[a])@w)


def profiles(traces,fs):
    # EEG input is channels x time in microvolts. Compute one unit map per band.
    x = traces-traces.mean(axis=0,keepdims=True)
    x -= x.mean(axis=1,keepdims=True)
    power = abs(np.fft.rfft(x*np.hanning(x.shape[1]),axis=1))**2
    freq = np.fft.rfftfreq(x.shape[1],1/fs)
    parts = []
    for lo,hi in BANDS:
        v = np.log(np.maximum(power[:,(freq>=lo)&(freq<hi)].mean(axis=1),1e-12))
        v -= v.mean()
        parts.append(v/max(np.linalg.norm(v),1e-12))
    return np.stack(parts)


def similarity_gap(epochs,fs,expected=None):
    names = sorted(set(epochs[0]).intersection(*epochs[1:]))
    require(len(names)>=4 and (expected is None or names==sorted(expected)),"Common EEG channels differ")
    a,b,c = [profiles(np.stack([epoch[k] for k in names]),fs) for epoch in epochs]
    return float(np.mean(np.sum((b-a)*c,axis=1)))


def calibration(early):
    base = np.array([behavior_gap(behavioral_fit(early[:i]+early[i+1:]),r) for i,r in enumerate(early)])
    gaps = np.array([r["eeg"] for r in early])
    scale = max(.05,float(np.sqrt(np.mean(gaps**2))))
    z = gaps/scale
    # For calibration only, index 1 is the known early response, 0 is its foil.
    def gradient(w):
        return 2*w-np.sum(z*expit(-(base+w*z)))
    bound = 1+abs(z).sum()
    return scale,float(brentq(gradient,-bound,bound))


def pick(gap,item):
    require(np.isfinite(gap),"Nonfinite prediction")
    if abs(gap)<=1e-10:
        return int(digest(json_bytes(["peers-tie-v1",item]))[:8],16)%2
    return int(gap>0)


def predict(repo,cache,inputs,workers):
    tree = blob_index(repo,REV)
    versions = {Path(p).name:v for p,v in blob_index(repo,ANNEX).items() if p.endswith(".log.rmet")}
    def person_run(person):
        session_data = {}
        def extract(q,training):
            s,n,fs = q["session"],q["list"],q["fs"]
            stem = f"sub-{person}/ses-{s}/eeg/sub-{person}_ses-{s}_task-ltpFR2"
            if s not in session_data:
                paths = [stem+"_eeg."+ext for ext in ("edf","bdf") if stem+"_eeg."+ext in tree]
                require(len(paths)==1,"No unique recording")
                spec = raw_spec(repo,tree,versions,paths[0],dataset="ds004395")
                rows = study_rows(git(repo,"cat-file","blob",tree[stem+"_events.tsv"]))
                raw = git(repo,"cat-file","blob",tree[stem+"_channels.tsv"]).decode("utf-8-sig")
                channels = {r["name"] for r in csv.DictReader(io.StringIO(raw),delimiter="\t") if r["type"]=="EEG"
                            and r["status"]=="good" and abs(float(r["sampling_frequency"])-fs)<.001}
                session_data[s] = rows,channels,spec
            rows,channels,spec = session_data[s]
            selected = [r for r in rows if r["trial"]==str(n)]
            study = sorted((r for r in selected if r["trial_type"]=="WORD"),key=lambda r:int(r["sample"]))
            starts = [int(r["sample"]) for r in selected if r["trial_type"]=="REC_START"]
            words = [r["item_name"] for r in study]
            require(len(starts)==1 and len(study)==len(set(words))==24,"Invalid list")
            if training:
                known = words.index(q["word"])
                foil = min((w for w in words if w!=q["word"]),key=lambda w:
                           digest(json_bytes(["peers-blind-foil-v1",person,s,n,w])))
                indices = [words.index(foil),known]
                recall_sample = q["sample"]
                require(q["position"]==known and abs((recall_sample-starts[0])/fs-q["lag_ms"]/1000)<.011,
                        "Training position or latency mismatch")
            else:
                require(spec==q["spec"] and q["recall_epoch"][1]==[-.75,-.25],"Test recording or recall window differs")
                indices = [words.index(c["word"]) for c in q["candidates"]]
                for i,c in zip(indices,q["candidates"]):
                    require(c["study_epoch"]==[int(study[i]["sample"]),[.15,.65]],"Test study epoch differs")
                recall_sample = q["recall_epoch"][0]
                channels = set(q["common_channels"])
            lag = (recall_sample-starts[0])/fs
            require(lag>0 and len(set(indices))==2,"Invalid response timing or candidates")
            source = RangeReader(spec,cache)
            ext = Path(spec["path"]).suffix[1:]
            epochs = [read_window(source,ext,fs,int(study[i]["sample"]),channels,(.15,.65),signals=True) for i in indices]
            epochs.append(read_window(source,ext,fs,recall_sample,channels,signals=True))
            gap = similarity_gap(epochs,fs,None if training else channels)
            record = dict(words=words,lag=lag,indices=indices,eeg=gap)
            if training:
                record["known"] = known
            return record,dict(spec=spec,parts=source.parts)

        train = inputs["training"][person]
        require(len(train)==8,"Incomplete personal training")
        qs = [q for q in inputs["questions"] if q["person"]==person]
        protected = {c["word"] for q in qs for c in q["candidates"]}
        require(len(qs)==2 and len(protected)==2 and max(q["session"] for q in train)<min(q["session"] for q in qs),
                "Test roster differs")
        early,early_bytes = zip(*(extract(q,True) for q in train))
        require(all(protected.isdisjoint(r["words"]) for r in early),"Test vocabulary in personal training")
        model = behavioral_fit(early)
        scale,weight = calibration(early)
        predictions = []
        late_bytes = []
        for q in qs:
            r,receipt = extract(q,False)
            base = behavior_gap(model,r)
            combined = base+weight*r["eeg"]/scale
            predictions.append(dict(id=q["id"],person=person,behavior=pick(base,q["id"]),combined=pick(combined,q["id"]),
                                    base_gap=base,combined_gap=combined,similarity_gap=r["eeg"]))
            late_bytes.append(receipt)
        return predictions,dict(train=early_bytes,test=late_bytes),dict(scale=scale,weight=weight)
    ledger,receipts,weights = [],{},{}
    people = sorted(inputs["training"])
    with ThreadPoolExecutor(workers) as pool:
        for p,(pred,raw,cal) in zip(people,pool.map(person_run,people)):
            ledger.extend(pred)
            receipts[p] = raw
            weights[p] = cal
    ledger.sort(key=lambda q:q["id"])
    require([r["id"] for r in ledger]==[q["id"] for q in inputs["questions"]] and len(ledger)==2*len(people),"Incomplete ledger")
    return ledger,dict(receipts=receipts,calibration=weights)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","inputs","ledger","evidence"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    inputs = json.loads(args.inputs.read_bytes())
    input_hash = digest(json_bytes(inputs))
    require(input_hash==json.loads((DOCS/"peers-recall-questions.json").read_bytes())["input_sha256"],"Input seal differs")
    predictions,evidence = predict(args.repo,args.cache,inputs,args.workers)
    args.ledger.write_bytes(json_bytes(predictions))
    args.evidence.write_bytes(json_bytes(evidence))
    print(json.dumps(dict(ledger_sha256=digest(json_bytes(predictions)),evidence_sha256=digest(json_bytes(evidence)),
                          input_sha256=input_hash,people=len(inputs["training"]),questions=len(predictions)),indent=2,sort_keys=True))
