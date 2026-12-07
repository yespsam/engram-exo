"""Expand the shuffled PAL1 first-report test with response-locked neural evidence."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path

import numpy as np
from scipy.optimize import minimize
from scipy.special import logsumexp

from engram.cartridge import atomic_write
from tools import pal_report as pal
from tools.wave_archive import program_nor, read_nor

NEW = ("R1056M", "R1060M", "R1063C", "R1065J", "R1066P", "R1069M", "R1078N", "R1082N",
       "R1086M", "R1087N", "R1089P", "R1090C", "R1091N", "R1095N", "R1097N", "R1100D",
       "R1102P", "R1106M", "R1109N", "R1111M", "R1112M", "R1118N", "R1121M", "R1130M")
SOURCES = pal.SOURCES.with_name("pal-expanded-sources.json")
MODEL = pal.DOCS / "pal-expanded-model.json"
SUPPORT = pal.DOCS / "pal-expanded-support.json"
LEDGER = pal.DOCS / "pal-expanded-banks.json"
MODES = ("cue", "voice")
METHODS = ("baseline", "voice", "blend")


def source(cache, p, suffix, sources=SOURCES, *, session=0):
    if session == 0 and p in pal.PEOPLE:
        return pal.source(cache, p, suffix)
    return pal.common.source(cache, f"sub-{p}_ses-{session}_task-PAL1_{suffix}", sources)


def enrollment(cache, people, sources=SOURCES, *, require_recording=False):
    truth, counts = {}, {}
    for p in people:
        meta = json.loads(source(cache, p, "acq-bipolar_ieeg.json", sources).read_text())
        fs = meta["SamplingFrequency"]
        events = pal.tsv(source(cache, p, "events.tsv", sources))
        rows, lists, excluded = pal.assess(events, fs)
        if require_recording:
            omitted = outside_recording(events, fs, meta["RecordingDuration"])
            if omitted:
                before = len(rows)
                rows, lists, excluded = pal.assess([r for r in events if int(r["list"]) not in omitted], fs)
                excluded["reports_outside_recording"] = before - len(rows)
                excluded["lists_outside_recording"] = sorted(omitted)
        truth[p] = rows
        counts[p] = dict(lists=lists, excluded=excluded, reported=len(rows),
                         errors=sum(y != c for _, _, c, y in rows),
                         label_sha256=hashlib.sha256(json.dumps(rows).encode()).hexdigest())
    return truth, counts


def clocks(rows, fs):
    numbers, study_samples, probes, vocal = [], [], [], []
    for number, study, queries, speech in pal.phase_rows(rows):
        if len(study) != 6 or len(queries) != 6:
            continue
        numbers.append(number)
        study_samples.extend(int(v["sample"]) for v in study)
        onsets = [int(v["sample"]) for v in queries]
        probes.extend(onsets)
        for j, (query, start, stop) in enumerate(zip(queries, onsets, onsets[1:]+[float("inf")])):
            # Unity can mark the previous probe's recording end just after the new onset.
            current = (r for r in speech if query["trial_type"] != "PROBE_START"
                       or int(r["probepos"]) == j+1)
            first = next((tick for tick in (int(r["sample"]) for r in current)
                          if start <= tick < stop), None)
            vocal.append(first if first is not None and 1 <= (first-start)/fs <= 5.05 else -1)
    return numbers, np.array(study_samples), np.array(probes), np.array(vocal)


def outside_recording(rows, fs, duration):
    """Exclude whole six-pair lists that need samples outside the recorded interval."""
    numbers, study, cue, voice = clocks(rows, fs)
    limit = int(np.floor(fs * duration))
    width = round(.5 * fs)
    voice = np.where(voice < 0, cue + round(fs), voice)
    first = np.minimum.reduce([study, cue, voice]) + round(-.75 * fs)
    stop = np.maximum.reduce([study + round(2.5 * fs), cue + round(.25 * fs),
                              voice + round(-.75 * fs)]) + width
    invalid = ((first < 0) | (stop > limit)).reshape(-1, 6).any(axis=1)
    return {n for n, bad in zip(numbers, invalid) if bad}


def extract_payloads(cache, p, sources=SOURCES, *, require_recording=False, session=0):
    """Build the exact feature payloads passed to the simulated NOR programmer."""
    from pyedflib import EdfReader
    rows = [{k:r[k] for k in ("list", "sample", "trial_type", "probepos")} for r in pal.tsv(source(cache, p, "events.tsv", sources, session=session))]
    channels = pal.tsv(source(cache, p, "acq-bipolar_channels.tsv", sources, session=session))
    meta = json.loads(source(cache, p, "acq-bipolar_ieeg.json", sources, session=session).read_text())
    fs = float(meta["SamplingFrequency"])
    if require_recording:
        omitted = outside_recording(rows, fs, meta["RecordingDuration"])
        rows = [r for r in rows if int(r["list"]) not in omitted]
    numbers, study, cue, voice = clocks(rows, fs)
    if not numbers:
        raise ValueError(f"No complete recorded six-pair lists: {p}")
    # The validity mask prevents scoring a placeholder for an ineligible response.
    v_anchor = np.where(voice < 0, cue + round(fs), voice)
    ticks = np.arange(round(.5*fs))
    def indices(anchor, seconds):
        return anchor[:, None] + round(seconds*fs) + ticks
    base_study, base_cue = indices(study, -.75), indices(cue, -.75)
    s_epochs = [indices(study, t) for t in (.25, 1., 1.75, 2.5)]
    q_epoch, v_epoch = indices(cue, .25), indices(v_anchor, -.75)
    segments = [base_study, base_cue, *s_epochs, q_epoch, v_epoch]
    features = {m: [] for m in MODES}
    with EdfReader(str(source(cache, p, "acq-bipolar_ieeg.edf", sources, session=session))) as edf:
        if (not np.allclose(edf.getSampleFrequencies(), fs, atol=.001, rtol=0) or
                edf.getSignalLabels() != [row["name"] for row in channels]):
            raise ValueError(f"Channel or sampling clock mismatch: {p}")
        if min(x.min() for x in segments)<0 or max(x.max() for x in segments)>=edf.getNSamples().min():
            raise ValueError(f"Epoch outside recording: {p}")
        for ch, row in enumerate(channels):
            if row["type"] not in ("ECOG","SEEG") or row.get("status") == "bad":
                continue
            trace = edf.readSignal(ch, digital=True)
            sb, qb = trace[base_study], trace[base_cue]
            learned = [pal.power_change(sb, trace[ix], fs) for ix in s_epochs]
            early = pal.power_change(qb, trace[q_epoch], fs)
            late = pal.power_change(qb, trace[v_epoch], fs)
            for m, enc, rec in (("cue",learned[0],early),("voice",np.mean(learned,axis=0),late)):
                features[m].append(np.stack([enc.reshape(-1,6,5),rec.reshape(-1,6,5)],axis=1))
    payloads = {}
    for mode in MODES:
        values = np.stack(features[mode], axis=-2).astype("<f4")
        if not np.isfinite(values).all():
            raise ValueError("Nonfinite EEG features")
        session_field = {"session": np.array(session)} if session else {}
        raw = pal.common.pack(**session_field, version=np.array(2), person=np.array(p), mode=np.array(mode),
                              lists=np.array(numbers,"<i2"), voice_valid=(voice>=0).reshape(-1,6), values=values)
        payloads[mode] = raw
    return payloads


def seal_one(cache, directory, p, sources=SOURCES, *, require_recording=False, session=0):
    directory.mkdir(exist_ok=True, parents=True)
    payloads = extract_payloads(cache, p, sources, require_recording=require_recording, session=session)
    files = {}
    for mode, raw in payloads.items():
        path = directory / f"{p}-{mode}.nor"
        image = program_nor(raw)
        if read_nor(image) != raw:
            raise ValueError("Bank readback differs")
        atomic_write(path,image)
        files[mode] = pal.common.fingerprint(path)
    return files


def read_archive(directory, p, expected=None, *, session=0):
    weights, scores = [], {}
    for m in MODES:
        path = directory / f"{p}-{m}.nor"
        if expected and pal.common.fingerprint(path) != expected[m]:
            raise ValueError("Bank fingerprint differs")
        with np.load(io.BytesIO(read_nor(path.read_bytes())),allow_pickle=False) as z:
            if (int(z["version"])!=2 or str(z["person"])!=p or str(z["mode"])!=m
                    or int(z.get("session", 0)) != session):
                raise ValueError("Unexpected archive")
            values = z["values"]
            numbers, valid = z["lists"].tolist(),z["voice_valid"]
        if m == "cue":
            lists, vocal = numbers, valid
        elif lists != numbers or not np.array_equal(vocal,valid):
            raise ValueError("Bank time grids disagree")
        scores["baseline" if m=="cue" else "voice"] = pal.similarities(values)
        for k in range(len(pal.BANDS)):
            band = pal.similarities(values[...,k:k+1])
            scale = band.std(axis=-1,keepdims=True)
            weights.append((band-band.mean(axis=-1,keepdims=True))/np.maximum(scale,1e-8))
    return dict(index={v:i for i,v in enumerate(lists)}, valid=vocal, scores=scores, evidence=np.stack(weights,axis=-1))


def training_examples(archives, truth, people):
    x, y, c = [], [], []
    for p in people:
        archive = archives[p]
        for num,j,cue,reported in truth[p]:
            i = archive["index"][num]
            if not archive["valid"][i,j]:
                raise ValueError("Missing annotated voice onset")
            x.append(archive["evidence"][i,j])
            y.append(reported)
            c.append(cue)
    return np.stack(x), np.array(y), np.array(c)


def fit(archives, truth, people):
    x, y, cue = training_examples(archives,truth,people)
    rows = np.arange(len(y))
    wrong = rows[cue!=y]
    margins = x[wrong,y[wrong]]-x[wrong,cue[wrong]]
    prior = np.full(x.shape[-1],1/x.shape[-1])
    def objective(w):
        logits = x @ w
        all_loss = (logsumexp(logits,axis=1)-logits[rows,y]).mean()
        wrong_loss = np.logaddexp(0,-(margins @ w)).mean()
        return .5*(all_loss+wrong_loss)+.5*np.sum((w-prior)**2)
    res = minimize(objective,prior,method="SLSQP",bounds=[(0,1)]*len(prior),
                   constraints=[dict(type="eq",fun=lambda w:w.sum()-1)], options={"maxiter":200,"ftol":1e-10})
    if not res.success:
        raise ValueError(res.message)
    return res.x


def predictions(archive, weights):
    return {**archive["scores"], "blend": archive["evidence"] @ weights}


def counts(archive, rows, scores):
    total = Counter(reports=len(rows), errors=0, correct=0., six_first=0., error_first=0., ties=0)
    for num,j,c,y in rows:
        i = archive["index"][num]
        if not archive["valid"][i,j]:
            raise ValueError("No valid prespeech samples")
        v = scores[i,j]
        first = pal.first_credit(v,y)
        total["six_first"] += first
        if c!=y:
            total["errors"] += 1
            credit = float(pal.credits(v[y]-v[c]))
            total["correct"] += credit
            total["ties"] += int(credit==.5)
            total["error_first"] += first
    return dict(total)


def summarize(per_person):
    total = {k:sum(s[k] for s in per_person) for k in per_person[0]}
    total["equal_person"] = float(np.mean([s["correct"]/s["errors"] for s in per_person if s["errors"]]))
    return total


def response_bins(cache, p, sources=SOURCES):
    rows = pal.tsv(source(cache, p, "events.tsv", sources))
    fs = json.loads(source(cache, p, "acq-bipolar_ieeg.json", sources).read_text())["SamplingFrequency"]
    lists, _, cue, voice = clocks(rows, fs)
    bins = np.digitize((voice-cue)/fs, (2., 3.)).reshape(-1, 6)
    return dict(zip(lists, bins))


def clock_model(cache, truth):
    # Cue order and response latency only. Each development participant has the same total weight.
    models = {}
    for errors_only, label in ((False, "all"), (True, "error")):
        accrued = np.zeros((3, 6, 6))
        for p, rows in truth.items():
            bins = response_bins(cache, p)
            freq = np.ones_like(accrued)
            for number, j, c, y in rows:
                if not errors_only or c != y:
                    freq[bins[number][j], j, y] += 1
            accrued += freq/freq.sum(axis=-1, keepdims=True)
        models[label] = (accrued/len(truth)).tolist()
    return models


def clock_performance(cache, p, rows, models, sources=SOURCES):
    bins = response_bins(cache, p, sources)
    result = Counter(reports=len(rows), errors=0, correct=0., six_first=0., error_first=0., ties=0)
    for number, j, c, y in rows:
        r = bins[number][j]
        v = np.asarray(models["all"][r][j])
        first = pal.first_credit(v, y)
        result["six_first"] += first
        if y != c:
            v = np.asarray(models["error"][r][j])
            credit = float(pal.credits(v[y]-v[c]))
            result["correct"] += credit
            result["errors"] += 1
            result["error_first"] += first
            result["ties"] += int(credit == .5)
    return dict(result)


def develop(cache, directory):
    truth,_ = enrollment(cache,pal.PEOPLE)
    archives = {p:read_archive(directory,p) for p in pal.PEOPLE}
    cv = {m:[] for m in METHODS}
    for p in pal.PEOPLE:
        weights = fit(archives,truth,[q for q in pal.PEOPLE if q!=p])
        for m,s in predictions(archives[p],weights).items():
            cv[m].append(counts(archives[p],truth[p],s))
    results = {m:summarize(v) for m,v in cv.items()}
    # Both alternatives are locked here. Only the development-selected one is tested for improvement.
    winner = max(("voice","blend"),key=lambda m:(results[m]["equal_person"],results[m]["six_first"],m=="voice"))
    return dict(selected=winner, development=results, weights=fit(archives,truth,pal.PEOPLE).tolist(),
                clocks=clock_model(cache,truth))


def commit(directory, model):
    outputs = {}
    for p in NEW:
        a = read_archive(directory,p)
        scored = predictions(a,np.array(model["weights"]))
        entry = {m:pal.common.fingerprint(directory/f"{p}-{m}.nor") for m in MODES}
        for m in ("baseline",model["selected"]):
            entry[m+"_decisions"] = pal.decision_digest(scored[m])
        outputs[p] = entry
    return outputs


def evaluate(cache, directory, model):
    truth, support = enrollment(cache,NEW)
    if support != json.loads(SUPPORT.read_text()):
        raise ValueError("Held-out labels differ from the commitment")
    ledger = json.loads(LEDGER.read_text())
    per = {}
    changes = Counter(gained=0, lost=0, unchanged=0, tied_comparisons=0)
    chosen = model["selected"]
    for p in NEW:
        a = read_archive(directory,p,ledger[p])
        sc = predictions(a,np.array(model["weights"]))
        per[p] = {"clock":clock_performance(cache,p,truth[p],model["clocks"])}
        for m in ("baseline",chosen):
            if pal.decision_digest(sc[m])!=ledger[p][m+"_decisions"]:
                raise ValueError("Candidate comparisons differ")
            per[p][m] = counts(a,truth[p],sc[m])
        for num,j,c,y in truth[p]:
            if c==y:
                continue
            i = a["index"][num]
            old,new = [float(pal.credits(sc[m][i,j,y]-sc[m][i,j,c])) for m in ("baseline",chosen)]
            changes["gained" if new>old else "lost" if new<old else "unchanged"] += 1
            changes["tied_comparisons"] += int(.5 in (old,new))
    methods = {m:summarize([s[m] for s in per.values()]) for m in ("baseline",chosen,"clock")}
    eligible = [s for s in per.values() if s[chosen]["errors"]]
    diffs = [(s[chosen]["correct"]-s["baseline"]["correct"])/s[chosen]["errors"] for s in eligible]
    ref = pal.exact_reference(diffs)
    above = pal.exact_reference([s[chosen]["correct"]/s[chosen]["errors"]-.5 for s in eligible])
    clock_ref = pal.exact_reference([(s[chosen]["correct"]-s["clock"]["correct"])/s[chosen]["errors"] for s in eligible])
    passed = (methods[chosen]["errors"]>=65 and len(eligible)>=10
              and methods[chosen]["correct"]>methods["baseline"]["correct"]
              and methods[chosen]["equal_person"]>max(.5,methods["baseline"]["equal_person"],methods["clock"]["equal_person"])
              and methods[chosen]["six_first"]>=methods["baseline"]["six_first"]
              and max(ref["p"], above["p"], clock_ref["p"])<=.05)
    return dict(selected=chosen, methods=methods, changes=dict(changes), participants=per,
                participants_with_errors=len(eligible), paired_reference=ref, chance_reference=above, clock_reference=clock_ref, passed=bool(passed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb",required=True)
    for verb in ("fetch","enroll","seal","develop","commit","score"):
        sub = verbs.add_parser(verb)
        if verb!="commit":
            sub.add_argument("cache",type=Path)
        if verb not in ("fetch","enroll"):
            sub.add_argument("directory",type=Path)
        if verb=="seal":
            sub.add_argument("person",choices=pal.PEOPLE+NEW)
    args = parser.parse_args()
    if args.verb=="fetch":
        pal.common.fetch(args.cache,SOURCES)
        return
    if args.verb=="enroll":
        result=enrollment(args.cache,NEW)[1]
    elif args.verb=="seal":
        result=seal_one(args.cache,args.directory,args.person)
    elif args.verb=="develop":
        result=develop(args.cache,args.directory)
    elif args.verb=="commit":
        result=commit(args.directory,json.loads(MODEL.read_text()))
    else:
        result=evaluate(args.cache,args.directory,json.loads(MODEL.read_text()))
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
