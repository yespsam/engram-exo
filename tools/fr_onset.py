"""Test single-epoch word onset detection in a held session of the same participant."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import ANNEX_REV, Unusable, blob_index
from tools.fr_order import REV, digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_three import prior_lists
from tools.fr_visible import comparison, session_reader, study_lists, win
from tools.fr_within_order import repeated_sources
from tools.pal_report import BANDS


def verified(path, lock, field):
    obj = json.loads(path.read_bytes())
    if digest(json_bytes(obj)) != json.loads(lock.read_bytes())[field]:
        raise ValueError(f"Commitment mismatch for {path}")
    return obj


def exclude_prior(root, sources):
    def previous(folder, name, lock):
        return verified(root/folder/(name+".json"), DOCS/(lock+".json"), name+"_sha256")
    excluded = prior_lists(previous("fr-visible", "ledger", "fr-visible-lock"))
    for group in previous("fr-order", "plan", "fr-order-lock").values():
        for question in group:
            for side in ("forward", "reverse"):
                p, n, _ = question[side]
                if p in sources:
                    excluded[p][min(sources[p])].add(n)
    for p, rows in previous("fr-within", "plan", "fr-within-order-lock")["all_trials"].items():
        for s, n, t, m, *_ in rows:
            excluded[p][s].add(n)
            excluded[p][t].add(m)
    for p, entry in previous("fr-three", "plan", "fr-three-plan").items():
        for block in entry["blocks"]:
            for item in block:
                for session, slots in zip(entry["sessions"], item["slots"]):
                    excluded[p][session].update(n for n, _ in slots)
    return excluded


def rank(*parts):
    return digest("|".join(map(str, ("exo-fr-onset-1", *parts))).encode())


def eligible_positions(block, durations):
    times = block["times"]
    return [i+1 for i in range(1, 11)
            if durations[i-1] > 0 and times[i-1]+durations[i-1] <= times[i]-.475
            and durations[i] >= 1.5 and times[i+1] >= times[i]+1.5]


def durations_for(repo, blob):
    rows = csv.DictReader(io.StringIO(git(repo, "cat-file", "blob", blob).decode("utf-8-sig")), delimiter="\t")
    out = defaultdict(dict)
    for r in rows:
        if r["trial_type"] == "WORD" and int(r["list"]) > 0:
            try:
                duration = float(r["duration"])
            except ValueError:
                duration = 0.
            out[int(r["list"])][int(r["serialpos"])] = duration
    return out


def new_visits(repo, person, sources, excluded):
    visits = {}
    old_sequences = set()
    first_two = sorted(sources)[:2]
    for s in sorted(set(first_two) | set(excluded)):
        blocks, reset = study_lists(repo, person, s, sources[s])
        old_sequences.update(tuple(blocks[n]["words"]) for n in excluded.get(s, ()) if n in blocks)
        if s in first_two:
            visits[s] = blocks, reset
    seen = old_sequences.copy()
    clean = {}
    for s, (blocks, reset) in visits.items():
        if reset:
            return {}
        allowed = {}
        for n, block in sorted(blocks.items()):
            sequence = tuple(block["words"])
            if n not in excluded.get(s, ()) and sequence not in seen:
                allowed[n] = block
            seen.add(sequence)
        clean[s] = allowed
    return clean


def make_plan(repo, root):
    sources = repeated_sources(repo)
    excluded = exclude_prior(root, sources)
    plan = {}
    for p, sessions in sorted(sources.items()):
        candidates = new_visits(repo, p, sessions, excluded[p])
        slots, used = [], set()
        for s, blocks in sorted(candidates.items()):
            duration = durations_for(repo, sessions[s])
            selected = []
            for n in sorted(blocks, key=lambda n: rank(p,s,n)):
                block = blocks[n]
                positions = eligible_positions(block, [duration[n][k] for k in range(1,13)])
                positions = [k for k in positions if block["words"][k-1] not in used]
                early = [k for k in positions if k<=6]
                late = [k for k in positions if k>=7]
                if early and late:
                    for choices in (early,late):
                        k = min(choices, key=lambda k: rank(p,s,n,k))
                        selected.append([n,k])
                        used.add(block["words"][k-1])
                if len(selected)==8:
                    break
            slots.append(selected)
        if len(slots)==2 and all(len(items)==8 for items in slots):
            plan[p] = dict(sessions=sorted(candidates), slots=slots)
    return plan


def log_profile(waves, rate):
    v = waves.astype(float)
    v -= v.mean(axis=-1, keepdims=True)
    freq = np.fft.rfftfreq(v.shape[-1], 1/rate)
    power = abs(np.fft.rfft(v*np.hanning(v.shape[-1])))**2
    energy = np.stack([power[..., (freq >= lo) & (freq < hi)].mean(axis=-1) for lo,hi in BANDS], axis=-1)
    logs = np.log(np.maximum(energy, 1e-12))
    return logs - logs.mean(axis=-1, keepdims=True)


def epochs(reader, blocks, slots, held):
    epoch, rate, ids = reader
    offsets = [round(t*rate) for t in ((-.45,.05,.55,1.05) if held else (-.45,.05))]
    width = round(.4*rate)
    good = np.ones(len(epoch.labels),dtype=bool)
    values = []
    for n,k in slots:
        block = blocks[n]
        samples, times = np.array(block["samples"]), np.array(block["times"])
        if samples.min()<0 or np.max(abs((samples-samples[0])/rate-(times-times[0]))) > .1:
            raise Unusable("list_sample_clock")
        start = int(samples[k-1])+offsets[0]
        raw, _ = epoch.windows(start,start,width+offsets[-1]-offsets[0])
        waves = np.stack([raw[:,i-offsets[0]:i-offsets[0]+width] for i in offsets])
        saturated = ((waves <= epoch.low[:,None]) | (waves >= epoch.high[:,None])).mean(axis=-1)
        good &= ((waves.max(axis=-1)>waves.min(axis=-1)) & (saturated<=.01)).all(axis=0)
        values.append(log_profile(waves,rate))
    return {ids[ch]:i for i,ch in enumerate(epoch.labels) if good[i]}, np.array(values)


def classify(training, held):
    means = training.mean(axis=0)
    variance = ((training - means)**2).mean(axis=(0,1))
    weights = (means[1]-means[0]) / np.maximum(variance,.25**2)
    return np.sum((held-means.mean(axis=0))*weights,axis=(-1,-2))


def prepare(repo, plan, cache, workers):
    sources = repeated_sources(repo)
    tree = blob_index(repo, REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX_REV).items() if k.endswith(".edf.log.rmet")}
    def run(p):
        q = plan[p]
        readers, packs = [], []
        entry = {"person":p}
        try:
            for j,s in enumerate(q["sessions"]):
                blocks, reset = study_lists(repo,p,s,sources[p][s])
                if reset:
                    raise Unusable("presentation_clock_reset")
                reader = session_reader(repo, tree, versions, cache, p,s)
                readers.append(reader)
                packs.append(epochs(reader,blocks,q["slots"][j],bool(j)))
            (a,train),(b,held) = packs
            shared = sorted(a.keys() & b.keys())
            if len(shared)<4:
                raise Unusable("too_few_shared_channels")
            scores = classify(train[:,:,[a[ch] for ch in shared]], held[:,:,[b[ch] for ch in shared]])
            if not np.isfinite(scores).all():
                raise ValueError("Nonfinite EEG scores")
            entry.update(status="usable",channels=len(shared),scores=scores.round(10).tolist())
        except Unusable as err:
            entry["status"] = str(err)
        entry["receipts"] = [dict(spec=r.source.spec,parts=r.source.parts) for r,_,_ in readers]
        return entry
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(run,sorted(plan)))


def ci(values):
    values = np.asarray(values)
    rng = np.random.default_rng(7803)
    draws = rng.choice(values,(20000,len(values)),replace=True).mean(axis=1)
    return np.quantile(draws,[.025,.975]).tolist()


def evaluate(records):
    measures = []
    for row in records:
        if row["status"]!="usable":
            continue
        x = np.array(row["scores"])
        before,after,early,late = x.T
        measures.append([np.mean([win(z) for z in v]) for v in
                         (-before,after,-early,late,after-before,late-early)])
    if not measures:
        return {"people":0,"gate":False}
    b,a,e,l,paired,sham_paired = np.array(measures).T
    real,sham = (b+a)/2, (e+l)/2
    chance = comparison((real-.5).tolist())
    timing = comparison((real-sham).tolist())
    def stats(v):
        return dict(mean=float(np.mean(v)),interval=ci(v))
    return dict(people=len(real),event_pairs=len(real)*8,windows=len(real)*16,
                real=stats(real),sham=stats(sham),difference=stats(real-sham),
                real_credit=float(real.sum()*16),sham_credit=float(sham.sum()*16),
                before_recall=float(np.mean(b)),after_recall=float(np.mean(a)),
                paired=stats(paired),sham_paired=stats(sham_paired),
                above_chance=chance,above_sham=timing,
                gate=len(real)>=20 and all(v["p"]<=.05 and v["difference"]>0 for v in (chance,timing)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd",required=True)
    p = sub.add_parser("plan")
    p.add_argument("repo",type=Path)
    p.add_argument("previous_root",type=Path)
    p.add_argument("output",type=Path)
    p = sub.add_parser("prepare")
    p.add_argument("repo",type=Path)
    p.add_argument("plan",type=Path)
    p.add_argument("cache",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--workers",type=int,default=8)
    p = sub.add_parser("score")
    p.add_argument("ledger",type=Path)
    args = parser.parse_args()
    if args.cmd=="plan":
        result = make_plan(args.repo,args.previous_root)
        info = dict(revision=REV,people=len(result),plan_sha256=digest(json_bytes(result)))
    elif args.cmd=="prepare":
        plan = verified(args.plan,DOCS/"fr-onset-plan.json","plan_sha256")
        result = prepare(args.repo,plan,args.cache,args.workers)
        info = dict(revision=REV,annex_revision=ANNEX_REV,ledger_sha256=digest(json_bytes(result)),
                    coverage=dict(Counter(row["status"] for row in result)))
    else:
        ledger = verified(args.ledger,DOCS/"fr-onset-features.json","ledger_sha256")
        print(json.dumps(evaluate(ledger),indent=2,sort_keys=True))
        return
    args.output.write_bytes(json_bytes(result))
    print(json.dumps(info,indent=2,sort_keys=True))


if __name__ == "__main__":
    main()
