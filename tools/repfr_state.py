"""Decode first versus second presentation in later lists using unseen target words."""
import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import Unusable, blob_index
from tools.fr_onset import ci, classify, log_profile, verified
from tools.fr_order import digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_visible import comparison, prefix, session_reader, win
from tools.repfr_repeat_inventory import untouched_visits
from tools.repfr_word import ANNEX, DATASET, REV, TASK, study_blocks


def pair_options(lists, excluded, salt):
    cells = defaultdict(lambda:[[],[]])
    for n,b in lists.items():
        occurrences = defaultdict(list)
        for pos,word in enumerate(b["words"]):
            occurrences[word].append(pos)
        for word,positions in occurrences.items():
            if len(positions)!=3 or word in excluded:
                continue
            for label,k in enumerate(positions[:2]):
                times,durations = b["times"],b["durations"]
                if (k==0 or b["words"][k-1]==word or durations[k]<.675 or durations[k-1]<=0
                        or times[k]-times[k-1]-durations[k-1]<.575
                        or (k+1<len(times) and times[k+1]-times[k]<.675)):
                    continue
                cell = (k,len(word),b["pool"],durations[k])
                cells[cell][label].append((n,k,word))
    edges = [edge for a,b in cells.values() for edge in product(a,b)
             if edge[0][0]!=edge[1][0] and edge[0][2]!=edge[1][2]]
    return sorted(edges,key=lambda e:digest(json_bytes([salt,e])))


def balanced_pairs(edges):
    outgoing = defaultdict(list)
    for edge in edges:
        outgoing[edge[0][0]].append(edge)
    def extend(current, start, remaining, lists, words):
        for edge in outgoing[current]:
            a,b = edge
            end = b[0]
            if a[2] in words or b[2] in words:
                continue
            if remaining==1:
                if end==start:
                    return [edge]
            elif end not in lists:
                suffix = extend(end,start,remaining-1,lists|{end},words|{a[2],b[2]})
                if suffix:
                    return [edge]+suffix
        return []
    chosen,used = [],set()
    for length in (2,3,4):
        if len(chosen)+length>12:
            continue
        for edge in edges:
            a,b = edge
            if a[2] in used or b[2] in used:
                continue
            tail = extend(b[0],a[0],length-1,{a[0],b[0]},used|{a[2],b[2]})
            if tail:
                for x,y in [edge]+tail:
                    chosen.append([list(x[:2]),list(y[:2])])
                    used.update((x[2],y[2]))
                if len(chosen)+length>12:
                    break
    return chosen


def split_visit(lists, omit, salt):
    ordered = sorted(lists,key=lambda n:(lists[n]["times"][0],n))
    best,merit = None,(0,0)
    for cut in range(2,len(ordered)-1):
        halves = [{n:lists[n] for n in part} for part in (ordered[:cut],ordered[cut:])]
        if max(b["times"][-1] for b in halves[0].values())>=min(b["times"][0] for b in halves[1].values()):
            continue
        vocabulary = [{w for b in side.values() for w in b["words"]} for side in halves]
        train,test = [balanced_pairs(pair_options(side,omit|blocked,salt))
                      for side,blocked in zip(halves,reversed(vocabulary))]
        value = (min(len(train),len(test)),len(train)+len(test))
        if value[0]>=2 and value>merit:
            merit = value
            best = dict(train=train,test=test,cut=cut)
    return best


def make_plan(repo, previous):
    visits = []
    for person,session,lists,omit in untouched_visits(repo,previous):
        split = split_visit(lists,omit,["exo-repfr-state-v1",person,session])
        if split:
            visits.append(dict(person=person,session=session,**split))
    return sorted(visits,key=lambda v:(v["person"],v["session"]))


def features(reader, fs, blocks, slots):
    arrays,good = [],np.ones(len(reader.labels),dtype=bool)
    for n,k in slots:
        b = blocks[n]
        times,samples = np.asarray(b["times"]),np.asarray(b["samples"])
        if np.max(abs((samples-samples[0])/fs-(times-times[0])))>.1:
            raise Unusable("list_sample_clock")
        anchor = int(samples[k])
        wave = np.stack(reader.windows(anchor+round(-.55*fs),anchor+round(.15*fs),round(.5*fs)))
        clip = ((wave<=reader.low[:,None]) | (wave>=reader.high[:,None])).mean(axis=-1)
        good &= ((wave.max(-1)>wave.min(-1)) & (clip<=.01)).all(axis=0)
        arrays.append(log_profile(wave,fs))
    return np.asarray(arrays),good


def decisions(training, held):
    # Training has pair, label, phase, channel, band; held has event, phase, channel, band.
    post = classify(training[:,:,1],held[:,1])
    pre = classify(training[:,:,0],held[:,0])
    onset = classify(training.reshape((-1,)+training.shape[2:]),held)
    scores = np.column_stack([post,pre,onset])
    if not np.isfinite(scores).all():
        raise ValueError("Nonfinite decision score")
    return scores


def held_slots(visit):
    return sorted(tuple(slot) for pair in visit["test"] for slot in pair)


def prepare(repo,plan,cache,workers):
    tree = blob_index(repo,REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX).items() if k.endswith(".edf.log.rmet")}
    def one(v):
        p,s = v["person"],v["session"]
        row = dict(person=p,session=s)
        reader = None
        try:
            reader,fs,_ = session_reader(repo,tree,versions,cache,p,s,task=TASK,dataset=DATASET)
            blocks = study_blocks(repo,tree,prefix(p,s,TASK)+"_events.tsv",p,s)
            fit,fit_ok = features(reader,fs,blocks,[slot for pair in v["train"] for slot in pair])
            test,test_ok = features(reader,fs,blocks,held_slots(v))
            good = fit_ok & test_ok
            if good.sum()<4:
                raise Unusable("insufficient_good_electrodes")
            fit = fit[:,:,good,:].reshape(len(v["train"]),2,2,int(good.sum()),-1)
            scores = decisions(fit,test[:,:,good,:])
            row.update(status="usable",channels=int(good.sum()),scores=scores.tolist())
        except Unusable as err:
            row["status"] = str(err)
        if reader is not None:
            row["receipt"] = dict(spec=reader.source.spec,parts=reader.source.parts)
        return row
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one,plan))


def evaluate(plan,ledger):
    if len(ledger)!=len(plan):
        raise ValueError("Incomplete ledger")
    people = defaultdict(Counter)
    for v,r in zip(plan,ledger):
        if (r["person"],r["session"])!=(v["person"],v["session"]):
            raise ValueError("Ledger session identity mismatch")
        if r["status"]!="usable":
            continue
        truth = {tuple(slot):i for pair in v["test"] for i,slot in enumerate(pair)}
        slots = held_slots(v)
        if len(r["scores"])!=len(truth) or len(truth)!=len(slots):
            raise ValueError("Duplicate or missing held event")
        acc = people[v["person"]]
        for slot,(post,pre,on_pre,on_post) in zip(slots,r["scores"]):
            y = truth[slot]
            p,b = (win(z*(2*y-1)) for z in (post,pre))
            acc.update(dict(n=1,post=p,pre=b,onset=win(-on_pre)+win(on_post)))
            acc["second" if y else "first"] += p
    if not people:
        return dict(people=0,gate=False)
    totals = sum(people.values(),Counter())
    means = {}
    stats = {}
    for name,scale in (("post",1),("pre",1),("onset",2),("first",.5),("second",.5)):
        x = np.array([p[name]/(scale*p["n"]) for p in people.values()])
        means[name]=x
        stats[name]=dict(credit=totals[name],windows=int(scale*totals["n"]),mean=float(x.mean()),interval=ci(x))
    tests = {}
    for name,delta in (("chance",means["post"]-.5),("pre",means["post"]-means["pre"]),("onset_chance",means["onset"]-.5)):
        tests[name] = dict(**comparison(delta.tolist()),interval=ci(delta))
    gate = len(people)>=20 and all(tests[k]["difference"]>0 and tests[k]["p"]<=.05 for k in ("chance","pre"))
    return dict(people=len(people),sessions=sum(r["status"]=="usable" for r in ledger),methods=stats,
                comparisons=tests,gate=gate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","previous_plan","output")),("prepare",("repo","plan","cache","output")),
                      ("score",("plan","ledger"))):
        p = sub.add_parser(cmd)
        for name in names:
            p.add_argument(name,type=Path)
        if cmd=="prepare":
            p.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    if args.cmd=="plan":
        previous = verified(args.previous_plan,DOCS/"repfr-word-plan.json","plan_sha256")
        result = make_plan(args.repo,previous)
        info = dict(revision=REV,plan_sha256=digest(json_bytes(result)),people=len({v["person"] for v in result}),
                    sessions=len(result),train_pairs=sum(len(v["train"]) for v in result),
                    test_pairs=sum(len(v["test"]) for v in result))
    else:
        plan = verified(args.plan,DOCS/"repfr-state-plan.json","plan_sha256")
        if args.cmd=="score":
            rows = verified(args.ledger,DOCS/"repfr-state-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,rows),sort_keys=True,indent=2))
            return
        result = prepare(args.repo,plan,args.cache,args.workers)
        info = dict(revision=REV,annex_revision=ANNEX,plan_sha256=digest(json_bytes(plan)),
                    ledger_sha256=digest(json_bytes(result)),coverage=dict(Counter(r["status"] for r in result)))
    args.output.write_bytes(json_bytes(result))
    print(json.dumps(info,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
