"""Extract word-free pre-vocal features and assign two candidate reports to two trials."""
import hashlib
import io
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from tools import pal_report as pal
from tools.wave_archive import program_nor, read_nor

SOURCES = Path(__file__).with_name("pal-same-cue-sources.json")


def path_for(root, p, s):
    return root / "banks" / f"{p}-{s}.nor"


def required_sessions(plan):
    return sorted({(e["p"],s) for items in plan.values() for e in items
                   for s in [e["reference_session"], *(key[0] for key in e["tests"])]})


def seal(raw, path, person, session, trials, leads, fs, *, sources=SOURCES):
    from pyedflib import EdfReader
    info = json.loads(sources.read_text())[raw.name]
    digest = hashlib.new("md5" if len(info["annex"]) == 32 else "sha256")
    with raw.open("rb") as stream:
        for block in iter(lambda:stream.read(4 << 20),b""):
            digest.update(block)
    if raw.stat().st_size != info["bytes"] or digest.hexdigest() != info["annex"]:
        raise ValueError("EDF differs from the pinned dataset: " + raw.name)
    keys = np.array([t.key for t in trials],dtype="<i4")
    anchors = np.array([(t.onset,t.voice) for t in trials],dtype="<i8")
    offsets = round(-.75*fs) + np.arange(round(.5*fs))
    before, after = [anchors[:,i,None]+offsets for i in (0,1)]
    values = np.empty((len(trials),len(leads),len(pal.BANDS)),dtype="<f4")
    with EdfReader(str(raw)) as edf:
        labels = edf.getSignalLabels()
        if len(set(labels)) != len(labels):
            raise ValueError("Duplicate EDF lead")
        for col,(name,_,_,_) in enumerate(leads):
            ch = labels.index(name)
            if abs(edf.getSampleFrequency(ch)-fs) > .001:
                raise ValueError("EDF sampling frequency mismatch")
            if before.min()<0 or after.max()>=edf.getNSamples()[ch]:
                raise ValueError("Window outside EDF")
            trace = edf.readSignal(ch,digital=True)
            values[:,col] = pal.power_change(trace[before],trace[after],fs)
    if not np.isfinite(values).all():
        raise ValueError("Non-finite pre-vocal features")
    payload = pal.common.pack(person=np.array(person),session=np.array(session),keys=keys,
                              anchors=anchors,leads=np.array(leads),values=values)
    image = program_nor(payload)
    if read_nor(image) != payload:
        raise ValueError("Input image readback failed")
    path.parent.mkdir(parents=True,exist_ok=True)
    atomic_write(path,image)


def read_bank(root, p, s, sha):
    path = path_for(root,p,s)
    if pal.common.fingerprint(path) != sha:
        raise ValueError("Pre-vocal image differs: " + path.name)
    with np.load(io.BytesIO(read_nor(path.read_bytes())),allow_pickle=False) as z:
        if str(z["person"])!=p or int(z["session"])!=s:
            raise ValueError("Unexpected pre-vocal image")
        keys = [tuple(x) for x in z["keys"].tolist()]
        leads = [tuple(x) for x in z["leads"].tolist()]
        return dict(keys=keys,index={k:i for i,k in enumerate(keys)},leads=leads,values=z["values"])


def assign(entry, banks):
    tests = [tuple(k) for k in entry["tests"]]
    refs = [[tuple(k) for k in group] for group in entry["refs"]]
    source = entry["reference_session"]
    sessions = sorted({source,tests[0][0],tests[1][0]})
    channels = sorted(set.intersection(*(set(banks[s]["leads"]) for s in sessions)))
    omitted = {k[:2] for k in tests}
    scaled,valid = {},[]
    for s in sessions:
        bank = banks[s]
        cols = [bank["leads"].index(ch) for ch in channels]
        raw = np.take(bank["values"],cols,axis=1).reshape(len(bank["keys"]),-1).astype(float)
        background = raw[[i for i,k in enumerate(bank["keys"]) if k[:2] not in omitted]]
        if len(background)<2:
            raise ValueError("Need two non-test calibration windows")
        sd = background.std(axis=0)
        valid.append(sd > 1e-8)
        scaled[s] = (raw-background.mean(axis=0))/np.where(sd>1e-8,sd,1.)
    shared = np.logical_and.reduce(valid)
    if shared.sum()<2:
        raise ValueError("Insufficient matching nonconstant features")
    def row(k):
        s = k[0]
        return scaled[s][banks[s]["index"][k],shared]
    patterns = np.stack([np.mean([row(k) for k in group],axis=0) for group in refs])
    scores = pal.common.correlations(np.stack([row(k) for k in tests]),patterns)
    margin = scores[0,0]+scores[1,1]-scores[0,1]-scores[1,0]
    return 1 if margin>1e-12 else -1 if margin< -1e-12 else 0
