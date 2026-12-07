"""Extract visual cue-locked features into simulated NOR, without looking at decoding outcomes."""
import io

import numpy as np

from engram.cartridge import atomic_write
from tools import pal_report as pal
from tools.wave_archive import program_nor, read_nor


def seal(path, destination, person, session, probes, channels, fs):
    from pyedflib import EdfReader
    onsets = np.array([t.onset for t in probes],dtype=np.int64)
    if not len(onsets):
        raise ValueError("Cannot seal an empty set of cues")
    width = round(.5*fs)
    def span(a,b):
        return np.arange(round(a*fs),round(b*fs))
    base = span(-.2,0)
    bins = [span(i/10,(i+1)/10) for i in range(1,7)]
    before = round(-.75*fs)+np.arange(width)
    after = round(.25*fs)+np.arange(width)
    # Read adjacent probes in one block per channel, avoiding long unused study intervals.
    steps = np.diff(onsets)
    breaks = np.flatnonzero((steps<=0) | (steps>12*fs))+1
    blocks = np.split(np.arange(len(onsets)),breaks)
    erp = np.empty((len(onsets),len(channels),6),dtype="<f4")
    band = np.empty((len(onsets),len(channels),len(pal.BANDS)),dtype="<f4")
    with EdfReader(str(path)) as edf:
        names = edf.getSignalLabels()
        if len(names)!=len(set(names)):
            raise ValueError("Duplicate EDF signal labels")
        for column,(name,_,_,_) in enumerate(channels):
            ch = names.index(name)
            if abs(edf.getSampleFrequency(ch)-fs)>.001:
                raise ValueError("Sampling frequency mismatch")
            for ii in blocks:
                first = int(onsets[ii[0]]+before[0])
                stop = int(onsets[ii[-1]]+after[-1]+1)
                if first<0 or stop>edf.getNSamples()[ch]:
                    raise ValueError("Epoch exceeds EDF")
                trace = edf.readSignal(ch,start=first,n=stop-first,digital=False)
                if len(trace)!=stop-first:
                    raise ValueError("Short EDF block")
                start = (onsets[ii]-first)[:,None]
                baseline = trace[start+base].mean(axis=1)
                erp[ii,column] = np.stack([trace[start+ix].mean(axis=1)-baseline for ix in bins],axis=1)
                band[ii,column] = pal.power_change(trace[start+before],trace[start+after],fs)
    if not (np.isfinite(erp).all() and np.isfinite(band).all()):
        raise ValueError("Nonfinite cue features")
    raw = pal.common.pack(version=np.array(1),person=np.array(person),session=np.array(session),
                          onsets=onsets,channels=np.array([r[0] for r in channels]),erp=erp,band=band)
    image = program_nor(raw)
    if read_nor(image)!=raw:
        raise ValueError("Simulated flash readback differs")
    destination.parent.mkdir(parents=True,exist_ok=True)
    atomic_write(destination,image)
    return pal.common.fingerprint(destination)


def unpack(path, p, session, trials, channels):
    with np.load(io.BytesIO(read_nor(path.read_bytes())),allow_pickle=False) as bank:
        if (int(bank["version"])!=1 or str(bank["person"])!=p or int(bank["session"])!=session
                or bank["onsets"].tolist()!=[t.onset for t in trials]
                or bank["channels"].tolist()!=[c[0] for c in channels]):
            raise ValueError("Single-cue image and event/channel clock differ")
        return {name:bank[name] for name in ("erp","band")}
