"""Reconstruct RepFR1 decisions from cached EDF bytes using separate channel and scoring code."""
import argparse
import csv
import hashlib
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_session(repo, cache, revision, receipt, with_ids=False):
    spec = receipt["spec"]
    stem = spec["path"].removesuffix("_acq-bipolar_ieeg.edf")
    def source(path):
        return subprocess.check_output(["git","-C",str(repo),"show",revision+":"+path]).decode("utf-8-sig")
    def rows(suffix):
        return csv.DictReader(io.StringIO(source(stem+suffix)),delimiter="\t")
    rate = float(json.loads(source(stem+"_acq-bipolar_ieeg.json"))["SamplingFrequency"])
    labels = {r["name"] for r in rows("_acq-bipolar_channels.tsv") if r["type"] in ("ECOG","SEEG")
              and r["reference"].lower()=="bipolar" and r.get("status","").lower()!="bad"
              and abs(float(r["sampling_frequency"])-rate)<=.001}
    lists = defaultdict(dict)
    for r in rows("_events.tsv"):
        if r["trial_type"]=="WORD" and int(r["list"])>0:
            lists[int(r["list"])][int(r["serialpos"])] = (
                r["item_name"].strip().upper(),int(r["sample"]),float(r["onset"]),float(r["duration"]))
    spans = []
    for key,sha in receipt["parts"].items():
        data = (cache/spec["annex"]/key).read_bytes()
        lo,hi = map(int,key.split("-"))
        require(len(data)==hi-lo+1 and hashlib.sha256(data).hexdigest()==sha,"Invalid EDF receipt")
        spans.append((lo,hi+1,data))
    hdr = max((data for lo,_,data in spans if lo==0),key=len)
    n = int(hdr[252:256])
    header = int(hdr[184:192])
    def field(start,width):
        return [hdr[256+start*n+j*width:256+start*n+(j+1)*width].decode("latin1").strip() for j in range(n)]
    names = field(0,16)
    sizes = list(map(int,field(216,8)))
    stride = sum(sizes)
    require(header+2*stride*int(hdr[236:244])==spec["size"],"EDF size differs")
    bounds = list(zip(map(int,field(120,8)),map(int,field(128,8))))
    channels = [j for j,name in enumerate(names) if name in labels and names.count(name)==1
                and abs(sizes[j]/float(hdr[244:252])-rate)<=.001]
    offsets = np.cumsum([0]+sizes).tolist()
    def read(ch, start, count):
        chunks = []
        while count:
            record,local = divmod(start,sizes[ch])
            n = min(count,sizes[ch]-local)
            address = header+2*(record*stride+offsets[ch]+local)
            lo,buf = next((lo,buf) for lo,hi,buf in spans if lo<=address and address+2*n<=hi)
            chunks.append(np.frombuffer(buf,dtype="<i2",offset=address-lo,count=n))
            start += n
            count -= n
        return np.concatenate(chunks)
    session = (lists,rate,channels,bounds,read)
    if with_ids:
        ids = {r["name"]:(r["name"],r["type"],r["units"],r["reference"].lower())
               for r in rows("_acq-bipolar_channels.tsv") if r["name"] in labels}
        return session + ({ch:ids[names[ch]] for ch in channels},)
    return session


def reconstruct(session, q):
    lists,fs,channels,bounds,read = session
    words = lists[q["list"]]
    slots = q["slots"]
    presented = [[words[i][0] for i in pair] for pair in slots]
    truth = [presented[0].index(w) for w in presented[2]]
    align = [presented[1].index(w) for w in presented[0]]
    require(truth==q["answers"] and align==q["align"],"Incorrect word pairing")
    require(all(max(a)<min(b) for a,b in zip(slots,slots[1:])),"Templates include a later event")
    require(all(pair==sorted(pair) and pair[1]-pair[0]<=6 for pair in slots),"Position mismatch")
    for w in presented[0]:
        require(sum(row[0]==w for row in words.values())==3,"Word was not presented three times")
    histories = [[pair[presented[s].index(w)] for s,pair in enumerate(slots)] for w in presented[0]]
    require(np.max(np.abs(np.diff(histories[0])-np.diff(histories[1])))<=5,"Repetition lag mismatch")
    flat = [k for pair in slots for k in pair]
    require(all(words[k][3]>=.525 and k>0 and words[k-1][3]>0 and
                words[k][2]-words[k-1][2]-words[k-1][3]>=.475 for k in flat),"Display timing mismatch")
    zero = words[0]
    require(max(abs((r[1]-zero[1])/fs-(r[2]-zero[2])) for r in words.values())<=.1,"Clock mismatch")
    width = round(.4*fs)
    banks = [[],[]]
    freq = np.fft.rfftfreq(width,1/fs)
    edges = np.rint(np.arange(41)*.01*fs).astype(int)
    for ch in channels:
        x = np.array([[read(ch,words[k][1]+round(offset*fs),width) for offset in (-.45,.1)]
                      for k in flat],dtype=float)
        lo,hi = bounds[ch]
        if np.any(x.min(-1)==x.max(-1)) or np.any(((x<=lo)|(x>=hi)).mean(-1)>.01):
            continue
        centered = x-x.mean(-1,keepdims=True)
        spectrum = abs(np.fft.rfft(centered*np.hanning(width)))**2
        powers = np.stack([np.log(np.maximum(1e-12,spectrum[...,(freq>=a)&(freq<b)].mean(-1)))
                           for a,b in ((4,8),(8,14),(14,30),(30,50),(70,100))],axis=-1)
        banks[0].append(powers-powers.mean(-1,keepdims=True))
        shape = centered/np.maximum(1.,x.std(-1,keepdims=True))
        banks[1].append(np.stack([shape[...,a:b].mean(-1) for a,b in zip(edges,edges[1:])],axis=-1))
    require(len(banks[0])>=4,"Too few channels")
    def normalized(v):
        return v/np.sqrt(np.sum(v*v))
    matrices = {}
    for mode,bank in enumerate(banks):
        feat = np.stack(bank,axis=2)
        def vector(stage,w,phase):
            v = feat[2*stage+presented[stage].index(w),phase].ravel()
            return normalized(v-v.mean())
        for name,phase,ref,which in [("combined",1,1,(0,1)),("pre",0,0,(0,1)),("post_to_pre",0,1,(0,1)),
                                     ("first",1,1,(0,)),("second",1,1,(1,))]:
            if mode and name not in ("combined","pre"):
                continue
            templates = [normalized(sum(vector(i,w,ref) for i in which)) for w in presented[0]]
            scores = np.array([[np.sum(vector(2,w,phase)*v) for v in templates] for w in presented[2]])
            key = ("wave" if name=="combined" else "wave_pre") if mode else name
            matrices[key] = scores
    return matrices,truth,len(banks[0]),(presented[0]==presented[2],presented[1]==presented[2]),set(presented[0])


def audit(repo,cache,revision,plan,ledger,expected):
    total = Counter()
    means = defaultdict(list)
    maximum = 0.
    for row in ledger:
        person = row["person"]
        sessions = {}
        seen_words,seen_lists = set(),set()
        sums = Counter()
        n = 0
        for group,out in zip(plan[person],row["groups"]):
            if out["status"]!="usable":
                continue
            directions = []
            for q,old in zip(group,out["values"]):
                s = str(q["session"])
                if s not in sessions:
                    sessions[s] = load_session(repo,cache,revision,row["receipts"][s])
                matrices,truth,channels,d,words = reconstruct(sessions[s],q)
                require(channels==old["channels"],"Channel count differs")
                require(not words & seen_words and (s,q["list"]) not in seen_lists,"Word or list was reused")
                seen_words.update(words)
                seen_lists.add((s,q["list"]))
                directions.append(d)
                for method,matrix in matrices.items():
                    error = float(np.max(abs(matrix-old[method])))
                    require(error<1e-10,"Similarity differs")
                    maximum = max(maximum,error)
                    for i,k in enumerate(truth):
                        diff = matrix[i,k]-matrix[i,1-k]
                        sums[method] += .5 if abs(diff)<=1e-10 else int(diff>0)
                n += 2
            require(np.all(np.sum(directions,axis=0)==1),"Word order unbalanced")
        if n:
            for method,m in sums.items():
                means[method].append(m/n)
            total.update(sums)
    for method,values in means.items():
        require(total[method]==expected["methods"][method]["credit"] and
                abs(np.mean(values)-expected["methods"][method]["mean"])<1e-12,"Aggregate differs")
    for label,baseline in [("pre",means["pre"]),("chance",.5)]:
        delta = np.array(means["combined"])-baseline
        wins,losses = int(sum(delta>0)),int(sum(delta<0))
        p = binomtest(wins,wins+losses,alternative="greater").pvalue if wins+losses else 1.
        require((wins,losses,p)==tuple(expected["comparisons"][label][k] for k in ("wins","losses","p")),
                "Participant test differs")
    return dict(people=len(means["combined"]),credit=dict(total),max_similarity_difference=maximum)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","plan","ledger","result"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    docs = Path(__file__).resolve().parents[1]/"docs"
    rev = json.loads((docs/"repfr-word-plan.json").read_bytes())["revision"]
    inputs = [json.loads(p.read_bytes()) for p in (args.plan,args.ledger,args.result)]
    print(json.dumps(audit(args.repo,args.cache,rev,*inputs),indent=2,sort_keys=True))
