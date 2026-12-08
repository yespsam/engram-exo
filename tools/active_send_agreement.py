"""Replay an agreement-or-retry receiver on the objective active-send questions."""
import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from tools.active_send import CHANNELS, LOCK, TRAIN, packed, source, value, windows
from tools.fr_order import json_bytes
from tools.recognition import predict
from tools.research_lock import check, create, file_digest
from tools.repfr_word_audit import require
from tools.wave_archive import nor_roundtrip

BOUNDS = ((30,45),(45,60),(60,75),(75,90))
DOCS = Path(__file__).resolve().parents[1]/"docs"
ROOT = DOCS.parent
METHOD = DOCS/"active-send-agreement-method-lock.json"
TARGET = DOCS/"active-send-agreement-targets.json"
PREDICTION = DOCS/"active-send-agreement-prediction-lock.json"
ARTIFACTS = dict(protocol=DOCS/"ACTIVE_SEND_AGREEMENT_PROTOCOL.md",receiver=Path(__file__),
                 feature_code=ROOT/"tools/active_send.py",ridge=ROOT/"tools/recognition.py",
                 nor=ROOT/"tools/wave_archive.py",cartridge=ROOT/"engram/cartridge.py",
                 serialization=ROOT/"tools/fr_order.py",lock_code=ROOT/"tools/research_lock.py",sources=LOCK)


def split_flashes(stim,stop):
    edges = np.diff(stim.astype(int),axis=1,prepend=0)>0
    times = np.flatnonzero(edges.any(axis=0))
    require(len(times)==10 and tuple(edges.sum(axis=1))==(5,5),"Invalid physical flash count")
    require(times[0]>=50 and times[-1]+90<=min(stim.shape[1],stop),"EEG window crosses recording or feedback")
    signs = np.where(edges[0,times],1,-1)
    groups = [np.flatnonzero(signs==side) for side in (-1,1)]
    first = np.sort(np.concatenate([g[:2] for g in groups]))
    last = np.sort(np.concatenate([g[-2:] for g in groups]))
    return times,signs,(np.arange(10),first,last)


def receiver(data,labels,stim,feedback,ids):
    vectors = {name:[] for name in ("ten","first","last")}
    leads = [(labels.index(a),labels.index(b)) for a,b in CHANNELS]
    for i in [*range(48),*ids]:
        times,signs,groups = split_flashes(stim[:,:,i],int(feedback[i])-1 if i>=48 else 4000)
        scalp = np.stack([data[a,:,i]-data[b,:,i] for a,b in leads])
        for name,ix in zip(vectors,groups):
            vectors[name].append(windows(scalp,times[ix],signs[ix],BOUNDS,(-25,0)).tolist())
    stored = json.loads(nor_roundtrip(packed(vectors)))
    predictions = {}
    for k,v in stored.items():
        x = np.asarray(v)
        require(x.shape==(48+len(ids),16) and np.isfinite(x).all(),"Incomplete receiver features")
        predictions[k] = predict(x[:48],TRAIN,x[48:]).tolist()
    return predictions


def extract(cache,*,answers):
    result = {} if answers else []
    for name,pin in sorted(json.loads(LOCK.read_bytes()).items()):
        person = Path(name).stem
        b = source(cache/name,pin,False)
        ready = ([value(x) for x in b["expected"][:48]]==TRAIN.tolist() and np.all(b["feedbacksamp"][:48]==0))
        if person=="P01":
            require(not ready,"Expected P01 calibration exclusion")
            continue
        require(ready and b["srate"]==250 and b["data"].shape[1:]==(4000,168),"Unexpected training or data shape")
        ids = [i for i in range(48,144) if b["feedbacksamp"][i]>0]
        missing = set(range(48,144))-set(ids)
        require(missing==({84} if person=="P13" else set()),"Objective trial exclusions differ")
        if answers:
            for i in ids:
                require(value(b["expected"][i]) is not None,"Not an objective trial")
                intent = value(b["intention"][i])
                require(intent in (0,1),"Unknown confirmed intention")
                result[f"{person}/{i+1}"] = intent
        else:
            estimates = receiver(b["data"],list(b["label"]),b["stim"],b["feedbacksamp"],ids)
            for j,i in enumerate(ids):
                bits = {k:v[j] for k,v in estimates.items()}
                result.append(dict(id=f"{person}/{i+1}",**bits,delivered=bits["first"] if bits["first"]==bits["last"] else None))
    require(len(result)==1631,"Unexpected objective trial roster")
    return result


def summarize(rows,key):
    ids = [r["id"] for r in rows]
    require(len(ids)==len(set(ids)) and set(ids)==set(key),"Ledger/answer roster differs")
    c = Counter({k:0 for k in ("correct_delivery","wrong_delivery","retry","ten_correct","ten_correct_on_delivered")})
    for r in rows:
        y = key[r["id"]]
        require(all(type(b) is int and b in (0,1) for b in (y,r["first"],r["last"],r["ten"])),"Invalid bit")
        expected = r["first"] if r["first"]==r["last"] else None
        require(type(r["delivered"]) is type(expected) and r["delivered"]==expected,"Delivery decision differs")
        c["ten_correct"]+=r["ten"]==y
        if expected is None:
            c["retry"]+=1
        else:
            c["ten_correct_on_delivered"]+=r["ten"]==y
            c["correct_delivery" if expected==y else "wrong_delivery"]+=1
    n = len(rows)
    delivered = n-c["retry"]
    return dict(attempts=n,delivered=delivered,**c,coverage=delivered/n,
                correct_given_delivered=c["correct_delivery"]/delivered if delivered else None,
                ten_correct_rate=c["ten_correct"]/n,ten_correct_rate_on_delivered=c["ten_correct_on_delivered"]/delivered if delivered else None,
                per_100_attempts={k:100*c[k]/n for k in ("correct_delivery","wrong_delivery","retry")})


def file_args(mapping):
    return [f"{k}={p}" for k,p in mapping.items()]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("key","method-lock","predict","prediction-lock","score"))
    parser.add_argument("cache",type=Path)
    parser.add_argument("out",type=Path)
    a = parser.parse_args()
    a.out.mkdir(exist_ok=True,parents=True)
    answer,ledger = a.out/"answers.json",a.out/"ledger.json"
    if a.stage=="key":
        key = extract(a.cache,answers=True)
        answer.write_bytes(json_bytes(key))
        report = dict(key_sha256=file_digest(answer),questions=len(key))
    elif a.stage in ("method-lock","prediction-lock"):
        files = dict(ARTIFACTS,targets=TARGET)
        if a.stage=="prediction-lock":
            files.update(method=METHOD,ledger=ledger)
        report = create(file_args(files),[f"answers={TARGET}#key_sha256"])
    elif a.stage=="predict":
        # Verify method inputs against the public lock; carry forward the committed answer hash.
        expected = json.loads(METHOD.read_bytes())["files"]
        actual = {k:file_digest(v) for k,v in dict(ARTIFACTS,targets=TARGET).items()}
        actual["answers"] = json.loads(TARGET.read_bytes())["key_sha256"]
        require(actual==expected,"Locked method or inputs differ")
        rows = extract(a.cache,answers=False)
        ledger.write_bytes(json_bytes(rows))
        report = dict(ledger_sha256=file_digest(ledger),questions=len(rows))
    else:
        check(json.loads(PREDICTION.read_bytes()),file_args(dict(ARTIFACTS,method=METHOD,targets=TARGET,ledger=ledger,answers=answer)))
        report = summarize(json.loads(ledger.read_bytes()),json.loads(answer.read_bytes()))
    print(json.dumps(report,indent=2,sort_keys=True))
