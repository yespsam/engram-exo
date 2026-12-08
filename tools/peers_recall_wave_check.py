"""Verify the pre-speech timing and raw EEG samples for one PEERS file per format."""
import argparse
import csv
import io
import json
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import RangeReader, blob_index, raw_spec
from tools.fr_order import digest, git, json_bytes
from tools.peers_personal_recall import REV
from tools.repfr_word_audit import require

ANNEX = "8ff10e917f1b950e1f023eae852cb8c93ad78181"


def decode(buf,width):
    if width==2:
        return np.frombuffer(buf,dtype="<i2")
    octets = np.frombuffer(buf,dtype=np.uint8).astype(np.int32).reshape(-1,3)
    unsigned = octets[:,0]+(octets[:,1]<<8)+(octets[:,2]<<16)
    return (unsigned^0x800000)-0x800000


def read_window(source,ext,fs,sample,channels,offsets=(-.75,-.25),*,signals=False):
    first = source.read(0,256)
    require((ext=="edf" and first[:8].strip()==b"0") or
            (ext=="bdf" and first[:8]==b"\xffBIOSEMI"),"Recording signature differs")
    require(b"+D" not in first[192:236],"Discontinuous file requires clock reconstruction")
    width = 2 if ext=="edf" else 3
    header,n = int(first[184:192]),int(first[252:256])
    records,seconds = int(first[236:244]),float(first[244:252])
    require(header==256+256*n and seconds>0,"Invalid signal header")
    table = source.read(256,header)
    def field(offset,size):
        return [table[offset*n+i*size:offset*n+(i+1)*size].decode("latin1").strip() for i in range(n)]
    labels = field(0,16)
    if signals:
        # Some EDF exporters include the signal type in the header, BIDS stores it separately.
        labels = [name[4:] if name.startswith("EEG ") and name[4:] in channels and name not in channels
                  else name for name in labels]
    sizes = [int(k) for k in field(216,8)]
    floors = list(map(int,field(120,8)))
    ceilings = list(map(int,field(128,8)))
    if signals:
        units = field(96,8)
        physical_min,physical_max = field(104,8),field(112,8)
        traces = {}
    stride = sum(sizes)*width
    require(source.spec["size"]==header+records*stride,"Size differs from native header")
    window = tuple(sample+round(t*fs) for t in offsets)
    count = round(fs*seconds)
    start,stop = window[0]//count,(window[1]-1)//count+1
    require(0<=start<stop<=records,"Epoch outside recording")
    data = source.read(header+start*stride,header+stop*stride)
    offset = 0
    good = []
    for i,(label,size) in enumerate(zip(labels,sizes)):
        if label in channels and labels.count(label)==1 and size==count:
            parts = [data[j*stride+offset:j*stride+offset+size*width] for j in range(stop-start)]
            signal = decode(b"".join(parts),width)[window[0]-start*count:window[1]-start*count]
            require(len(signal)==window[1]-window[0],"Short pre-speech signal")
            if signal.max()>signal.min() and np.mean((signal<=floors[i])|(signal>=ceilings[i]))<=.01:
                good.append(label)
                if signals:
                    unit = units[i].replace("µ","u").replace("μ","u").lower()
                    multiplier = {"uv":1.,"mv":1000.,"v":1e6}.get(unit)
                    require(multiplier is not None,"Unknown EEG unit")
                    lo,hi = float(physical_min[i]),float(physical_max[i])
                    require(hi!=lo and ceilings[i]>floors[i],"Invalid signal calibration")
                    traces[label] = multiplier*(lo+(signal.astype(float)-floors[i])*(hi-lo)/(ceilings[i]-floors[i]))
        offset+=size*width
    require(len(good)>0,"No varying EEG channel")
    if signals:
        return traces
    return set(good),dict(format=ext,sampling_hz=fs,window_samples=window[1]-window[0],
                varying_nonclipped_channels=len(good),downloaded_bytes=sum(
                    int(b)-int(a)+1 for a,b in (k.split("-") for k in source.parts)))


def check(repo,cache,plan,summary):
    require(digest(json_bytes(plan))==summary["selected_sha256"],"Test selection differs")
    tree = blob_index(repo,REV)
    versions = {Path(p).name:v for p,v in blob_index(repo,ANNEX).items() if p.endswith(".log.rmet")}
    examples = [r["targets"][0] for r in plan["reciprocal"]]
    results,receipts = {},{}
    for ext in ("edf","bdf"):
        options = [q for q in examples if q["path"].endswith("."+ext)]
        if not options:
            continue
        q = min(options,key=lambda q:q["path"])
        path = q["path"]
        stem = path.rsplit("_eeg.",1)[0]
        def rows(suffix):
            return csv.DictReader(io.StringIO(git(repo,"cat-file","blob",tree[stem+suffix]).decode("utf-8-sig")),delimiter="\t")
        events = [r for r in rows("_events.tsv") if r["trial"]==str(q["list"])]
        voices = sorted((r for r in events if r["trial_type"].startswith("REC_WORD")),key=lambda r:int(r["sample"]))
        require(voices[0]["trial_type"]=="REC_WORD" and voices[0]["item_name"]==q["word"]
                and int(voices[0]["sample"])==q["sample"],"First spoken word or sample changed")
        channels = {r["name"] for r in rows("_channels.tsv") if r["type"]=="EEG" and r["status"]=="good"
                    and abs(float(r["sampling_frequency"])-q["fs"])<.001}
        spec = raw_spec(repo,tree,versions,path,dataset="ds004395")
        source = RangeReader(spec,cache)
        _,results[ext] = read_window(source,ext,q["fs"],q["sample"],channels)
        receipts[ext] = dict(spec=spec,parts=source.parts)
    return receipts,dict(annex_revision=ANNEX,receipts_sha256=digest(json_bytes(receipts)),checks=results)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("repo","cache","plan","summary","receipts"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    receipts,summary = check(args.repo,args.cache,json.loads(args.plan.read_bytes()),json.loads(args.summary.read_bytes()))
    args.receipts.write_bytes(json_bytes(receipts))
    print(json.dumps(summary,sort_keys=True,indent=2))
