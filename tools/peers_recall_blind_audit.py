"""Independently replay sealed choices from verified bytes without opening the scoring key."""
import argparse
import csv
import io
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import softmax

from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.peers_personal_recall import REV
from tools.peers_recall_blind import study_rows
from tools.repfr_word_audit import require


def byte_maps(cache,receipt,anchors,names,rate):
    spec = receipt["spec"]
    spans = []
    for key,sha in receipt["parts"].items():
        start,last = map(int,key.split("-"))
        data = (cache/spec["annex"]/key).read_bytes()
        require(len(data)==last-start+1 and hashlib.sha256(data).hexdigest()==sha,"Raw range receipt differs")
        spans.append((start,last+1,data))
    def read(start,count):
        for lo,hi,raw in spans:
            if lo<=start and start+count<=hi:
                return raw[start-lo:start-lo+count]
        raise ValueError("Required byte range missing")
    h = read(0,256)
    n = int(h[252:256])
    length = int(h[184:192])
    native = read(256,length-256)
    def fields(pos,width):
        return [native[pos*n+i*width:pos*n+(i+1)*width].decode("latin1").strip() for i in range(n)]
    labels = fields(0,16)
    labels = [s.removeprefix("EEG ") if s not in names and s.removeprefix("EEG ") in names else s for s in labels]
    width = 3 if spec["path"].endswith(".bdf") else 2
    sizes = list(map(int,fields(216,8)))
    offsets = np.cumsum([0]+sizes[:-1])
    stride = sum(sizes)*width
    bounds = list(zip(map(int,fields(120,8)),map(int,fields(128,8))))
    calibration = list(zip(map(float,fields(104,8)),map(float,fields(112,8)),fields(96,8)))
    all_traces = []
    for j,name in enumerate(labels):
        if name not in names or labels.count(name)!=1 or abs(sizes[j]/float(h[244:252])-rate)>.001:
            continue
        windows = []
        lo,hi = bounds[j]
        pmin,pmax,unit = calibration[j]
        scale = (pmax-pmin)/(hi-lo)*{"uv":1.,"mv":1e3,"v":1e6}[unit.lower().replace("µ","u").replace("μ","u")]
        for sample,a,b in anchors:
            begin,end = sample+round(a*rate),sample+round(b*rate)
            blocks = []
            while begin<end:
                record,at = divmod(begin,sizes[j])
                take = min(end-begin,sizes[j]-at)
                buf = read(length+record*stride+int(offsets[j]+at)*width,take*width)
                if width==3:
                    triplets = np.frombuffer(buf,np.uint8).reshape(-1,3).astype(np.int64)
                    u = triplets@np.array([1,256,65536])
                    trace = np.where(u>=2**23,u-2**24,u)
                else:
                    trace = np.frombuffer(buf,np.dtype("<i2")).astype(np.int64)
                blocks.append(trace)
                begin+=take
            x = np.concatenate(blocks)
            if np.ptp(x)==0 or ((x<=lo)|(x>=hi)).mean()>.01:
                break
            windows.append((x-lo)*scale+pmin*{"uv":1.,"mv":1e3,"v":1e6}[unit.lower().replace("µ","u").replace("μ","u")])
        if len(windows)==3:
            all_traces.append(windows)
    require(len(all_traces)>=4,"Missing valid channels")
    x = np.stack(all_traces,axis=1)
    x -= x.mean(1,keepdims=True)
    x -= x.mean(2,keepdims=True)
    power = np.abs(np.fft.rfft(x*np.hanning(x.shape[2]),axis=2))**2
    f = np.fft.rfftfreq(x.shape[2],1/rate)
    diffs = []
    for lo,hi in ((4,8),(8,14),(14,30),(30,45)):
        maps = np.log(np.maximum(1e-12,power[:,:,(f>=lo)&(f<hi)].mean(axis=2)))
        maps -= maps.mean(1,keepdims=True)
        maps /= np.maximum(1e-12,np.linalg.norm(maps,axis=1,keepdims=True))
        diffs.append(maps[2]@(maps[1]-maps[0]))
    return float(np.mean(diffs))


def design(trial,median):
    words,delay,_,_ = trial
    out = []
    d = np.clip(np.log(delay/median),-2,2)
    for pos,word in enumerate(words):
        a,b = np.exp(-pos/3),np.exp(-(23-pos)/3)
        out.append([a,b,(len(word)-6)/3,a*d,b*d])
    return np.array(out)


def baseline(train,target):
    median = np.median([v[1] for v in train])
    x = np.array([design(v,median) for v in train])
    chosen = x[np.arange(len(x)),[v[2][1] for v in train]].sum(0)
    w = np.zeros(5)
    for _ in range(50):
        p = softmax(x@w,axis=1)
        avg = (p[:,:,None]*x).sum(1)
        residual = x-avg[:,None,:]
        h = np.eye(5)+np.einsum("ij,ijk,ijl->kl",p,residual,residual)
        step = np.linalg.solve(h,avg.sum(0)-chosen+w)
        w -= step
        if np.max(abs(step))<1e-11:
            break
    a,b = target[2]
    z = design(target,median)@w
    return z[b]-z[a]


def audit(repo,cache,inputs,rows,evidence,*,seal=None):
    if seal is None:
        seal = json.loads((DOCS/"peers-recall-blind-predictions.json").read_bytes())
    require(all(digest(json_bytes(obj))==seal[k+"_sha256"] for obj,k in (
        (inputs,"input"),(rows,"ledger"),(evidence,"evidence"))),"Public hashes differ")
    ledger = {r["id"]:r for r in rows}
    max_error = 0.
    total = 0
    for p,known in inputs["training"].items():
        held = [q for q in inputs["questions"] if q["person"]==p]
        train,tests = [],[]
        for side,examples,bank in (("train",known,train),("test",held,tests)):
            for q,receipt in zip(examples,evidence["receipts"][p][side]):
                stem = receipt["spec"]["path"].rsplit("_eeg.",1)[0]
                tab = study_rows(git(repo,"show",REV+":"+stem+"_events.tsv"))
                subset = [r for r in tab if r["trial"]==str(q["list"])]
                study = sorted((r for r in subset if r["trial_type"]=="WORD"),key=lambda r:int(r["sample"]))
                words = [r["item_name"] for r in study]
                start = next(int(r["sample"]) for r in subset if r["trial_type"]=="REC_START")
                fs = q["fs"]
                if side=="train":
                    table = git(repo,"show",REV+":"+stem+"_channels.tsv").decode("utf-8-sig")
                    names = {r["name"] for r in csv.DictReader(io.StringIO(table),delimiter="\t") if r["type"]=="EEG"
                             and r["status"]=="good" and abs(float(r["sampling_frequency"])-fs)<.001}
                    other = sorted((w for w in words if w!=q["word"]),key=lambda w:
                              digest(json_bytes(["peers-blind-foil-v1",p,q["session"],q["list"],w])))[0]
                    ids = [words.index(other),words.index(q["word"])]
                    sample = q["sample"]
                else:
                    names = set(q["common_channels"])
                    ids = [words.index(c["word"]) for c in q["candidates"]]
                    sample = q["recall_epoch"][0]
                anchors = [(int(study[i]["sample"]),.15,.65) for i in ids]+[(sample,-.75,-.25)]
                gap = byte_maps(cache,receipt,anchors,names,fs)
                bank.append((words,(sample-start)/fs,ids,gap))
        offsets = np.array([baseline(train[:i]+train[i+1:],r) for i,r in enumerate(train)])
        z = np.array([r[3] for r in train])
        scale = max(.05,np.linalg.norm(z)/np.sqrt(len(z)))
        z /= scale
        w = minimize_scalar(lambda w:np.logaddexp(0,-offsets-w*z).sum()+w*w,
                            bounds=(-10,10),method="bounded",options={"xatol":1e-12}).x
        for q,r in zip(held,tests):
            b = baseline(train,r)
            c = b+w*r[3]/scale
            old = ledger[q["id"]]
            errs = [abs(v-old[k]) for v,k in ((b,"base_gap"),(c,"combined_gap"),(r[3],"similarity_gap"))]
            max_error = max(max_error,*errs)
            for val,k in ((b,"behavior"),(c,"combined")):
                pick = int(val>0) if abs(val)>1e-10 else int(digest(json_bytes(["peers-tie-v1",q["id"]]))[:8],16)%2
                require(pick==old[k],"Independent choice differs")
            total+=1
    require(total==len(rows)==seal["questions"] and total==2*len(inputs["training"]) and max_error<1e-5,"Independent score differs")
    return dict(questions=total,choices_verified=2*total,early_trials=8*len(inputs["training"]),
                maximum_absolute_score_error=max_error,ledger_sha256=seal["ledger_sha256"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","inputs","ledger","evidence"):
        parser.add_argument(name,type=Path)
    a = parser.parse_args()
    print(json.dumps(audit(a.repo,a.cache,*(json.loads(p.read_bytes()) for p in (a.inputs,a.ledger,a.evidence))),
                     sort_keys=True,indent=2))
