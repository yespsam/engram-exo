"""Classify opposite oral-report outcomes for repeated FR1 words across visits."""
import argparse
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import ANNEX_REV, Unusable, blob_index
from tools.fr_onset import ci, verified
from tools.fr_order import REV, digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_report_dose import blocks_and_reports
from tools.fr_same_word_report_inventory import candidates, eligible_maps, sources_and_exclusions
from tools.fr_visible import comparison, credit, prefix, session_reader, win
from tools.repfr_report import slots
from tools.repfr_state import decisions, features
from tools.repfr_word import REV as REP_REV


def make_plan(repo, rep_repo, root):
    old = verified(root/"fr-report-dose/plan.json", DOCS/"fr-report-dose-plan.json", "plan_sha256")
    donors = {p: q["train"] for p,q in old.items()}
    targets = []
    sources, excluded = sources_and_exclusions(repo, rep_repo)
    for p,maps in eligible_maps(repo, root, sources, excluded):
        for a,b in combinations(sorted(maps), 2):
            _, options = candidates(maps[a], maps[b])
            if not options:
                continue
            def key(pair):
                return digest(json_bytes(["exo-fr-same-word-report-v1",p,a,b,sorted(pair)]))
            words = sorted(min(options, key=key))
            locations = [[list(maps[s][w][:2]) for w in words] for s in (a,b)]
            targets.append(dict(person=p, sessions=[a,b], words=words, slots=locations,
                                answers=[1-maps[a][w][-1] for w in words]))
    if set(donors) & {q["person"] for q in targets}:
        raise ValueError("Training and test participants overlap")
    return dict(donors=donors, targets=targets)


def pooled(x):
    return np.moveaxis(np.quantile(x, [.25,.5,.75], axis=-2), 0, -2)


def usable_groups(donors, words, lists):
    groups = []
    people = 0
    for donor in donors:
        selected = [x for targets,vocab,x in donor if not (words & vocab or lists & targets)]
        if selected:
            people += 1
            groups.extend(selected)
    if people < 10 or 2*len(groups) < 20:
        raise Unusable("insufficient_training")
    return np.concatenate(groups),people


def prepare(repo, plan, cache, workers):
    tree = blob_index(repo, REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo, ANNEX_REV).items() if k.endswith(".edf.log.rmet")}

    def visit(p, s):
        reader,rate,ids = session_reader(repo,tree,versions,cache,p,s)
        blocks,_ = blocks_and_reports(repo,p,s,tree[prefix(p,s)+"_events.tsv"])
        return reader,rate,ids,blocks

    def receipt(reader):
        return dict(spec=reader.source.spec,parts=reader.source.parts)

    def donor(p):
        questions = plan["donors"][p]
        events = slots(questions)
        s = events[0][0]
        reader = None
        row = dict(person=p)
        groups = []
        try:
            reader,rate,_,blocks = visit(p,s)
            x,good = features(reader,rate,blocks,[(n,k) for _,n,k in events])
            if good.sum() < 4:
                raise Unusable("insufficient_good_electrodes")
            fit = pooled(x[:,:,good,:]).reshape(8,2,2,3,5)
            for i in range(0,8,2):
                coords = events[2*i:2*i+4]
                targets = {blocks[n]["words"][k] for _,n,k in coords}
                vocab = {w for _,n,_ in coords for w in blocks[n]["words"]}
                groups.append((targets,vocab,fit[i:i+2]))
            row.update(status="usable",channels=int(good.sum()))
        except Unusable as err:
            row["status"] = str(err)
        if reader is not None:
            row["receipt"] = receipt(reader)
        return row,groups

    by_person = defaultdict(list)
    for i,q in enumerate(plan["targets"]):
        by_person[q["person"]].append((i,q["sessions"],q["slots"]))

    with ThreadPoolExecutor(workers) as pool:
        donors = list(pool.map(donor, sorted(plan["donors"])))
        bank = [groups for _,groups in donors if groups]

        def target(p):
            rows, reads = [], {}
            for i,sessions,coords in by_person[p]:
                row = dict(index=i)
                try:
                    spans, channels, words, vocab = [], [], set(), set()
                    for s,events in zip(sessions,coords):
                        if s not in reads:
                            reads[s] = visit(p,s)
                        reader,rate,ids,blocks = reads[s]
                        x,good = features(reader,rate,blocks,events)
                        spans.append(x)
                        channels.append({ids[name]:j for j,name in enumerate(reader.labels) if good[j]})
                        words.update(blocks[n]["words"][k] for n,k in events)
                        vocab.update(w for n,_ in events for w in blocks[n]["words"])
                    shared = sorted(channels[0].keys() & channels[1].keys())
                    if len(shared)<4:
                        raise Unusable("insufficient_common_electrodes")
                    held = np.concatenate([pooled(x[:,:,[idx[ch] for ch in shared],:]) for x,idx in zip(spans,channels)])
                    train,people = usable_groups(bank,words,vocab)
                    scores = decisions(train,held).reshape(2,2,4)
                    row.update(status="usable",scores=scores.tolist(),channels=len(shared),
                               training_people=people,training_pairs=len(train))
                except Unusable as err:
                    row["status"] = str(err)
                rows.append(row)
            return dict(person=p,rows=rows,receipts={str(s):receipt(v[0]) for s,v in reads.items()})
        targets = list(pool.map(target, sorted(by_person)))
    return dict(donors=[r for r,_ in donors],targets=targets)


def evaluate(plan, ledger):
    rates = defaultdict(list)
    totals = Counter()
    scales = dict(post=1,pre=1,word_post=2,word_pre=2,onset=8)
    people = defaultdict(list)
    for group in ledger["targets"]:
        for r in group["rows"]:
            people[group["person"]].append(r)
    expected = defaultdict(list)
    for i,q in enumerate(plan["targets"]):
        expected[q["person"]].append(i)
    if set(expected)!=set(people) or any([r["index"] for r in rows]!=expected[p] for p,rows in people.items()):
        raise ValueError("Ledger does not cover the locked questions")
    count = 0
    for rows in people.values():
        amounts = Counter()
        n = 0
        for r in rows:
            if r["status"]!="usable":
                continue
            q = plan["targets"][r["index"]]
            scores = np.asarray(r["scores"])
            if scores.shape!=(2,2,4) or not np.isfinite(scores).all() or sorted(q["answers"])!=[0,1]:
                raise ValueError("Invalid decisions or oral-report assignment")
            for col,name in enumerate(("post","pre")):
                one,joint = credit(scores[:,:,col].T,q["answers"])
                amounts[name] += joint
                amounts["word_"+name] += 2*one
            amounts["onset"] += sum(win(-a)+win(b) for a,b in scores[:,:,2:].reshape(4,2))
            n += 1
        if n:
            totals.update(amounts)
            count += n
            for k,v in amounts.items():
                rates[k].append(v/(n*scales[k]))
    if not count:
        return dict(people=0,visit_pairs=0,gate=False)
    methods = {k:dict(credit=totals[k],decisions=count*scales[k],mean=float(np.mean(v)),interval=ci(v))
               for k,v in rates.items()}
    main = np.asarray(rates["post"])
    tests = {k:dict(**comparison(d.tolist()),interval=ci(d))
             for k,d in (("chance",main-.5),("pre",main-rates["pre"]))}
    return dict(people=len(main),visit_pairs=count,methods=methods,comparisons=tests,
                gate=len(main)>=20 and all(t["p"]<=.05 and t["difference"]>0 for t in tests.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","rep_repo","root","output")),("prepare",("repo","plan","cache","output")),
                      ("score",("plan","ledger"))):
        child = sub.add_parser(cmd)
        for name in names:
            child.add_argument(name,type=Path)
        if cmd=="prepare":
            child.add_argument("--workers",type=int,default=8)
    a = parser.parse_args()
    if a.cmd=="plan":
        data = make_plan(a.repo,a.rep_repo,a.root)
        qs = data["targets"]
        info = dict(revision=REV,repfr_revision=REP_REV,plan_sha256=digest(json_bytes(data)),
                    training_people=len(data["donors"]),training_pairs=sum(map(len,data["donors"].values())),
                    test_people=len({q["person"] for q in qs}),visit_pairs=len(qs))
    else:
        plan = verified(a.plan,DOCS/"fr-same-word-report-plan.json","plan_sha256")
        if a.cmd=="score":
            ledger = verified(a.ledger,DOCS/"fr-same-word-report-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,ledger),indent=2,sort_keys=True))
            return
        data = prepare(a.repo,plan,a.cache,a.workers)
        rows = [r for group in data["targets"] for r in group["rows"]]
        usable = [r for r in rows if r["status"]=="usable"]
        info = dict(revision=REV,annex_revision=ANNEX_REV,plan_sha256=digest(json_bytes(plan)),
                    ledger_sha256=digest(json_bytes(data)),pair_coverage=dict(Counter(r["status"] for r in rows)),
                    donor_coverage=dict(Counter(r["status"] for r in data["donors"])),
                    training_people_range=[min(r["training_people"] for r in usable),max(r["training_people"] for r in usable)] if usable else [],
                    training_pairs_range=[min(r["training_pairs"] for r in usable),max(r["training_pairs"] for r in usable)] if usable else [])
    a.output.write_bytes(json_bytes(data))
    print(json.dumps(info,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
