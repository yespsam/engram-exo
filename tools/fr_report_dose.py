"""Independent single-visit FR1 cohort and within-participant training-dose comparison."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path

import numpy as np

from tools.fr_neural_wave import ANNEX_REV, Unusable, blob_index
from tools.fr_onset import ci, classify, verified
from tools.fr_order import REV, TABLE, digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_visible import comparison, prefix, session_reader, study_lists, win
from tools.repfr_report import balanced_side, clean_window, ordered_slots, slots
from tools.repfr_report_inventory import report_pairs
from tools.repfr_state import decisions, features
from tools.repfr_word import EVENTS as REP_EVENTS, REV as REP_REV


def blocks_and_reports(repo,p,s,blob):
    blocks,reset=study_lists(repo,p,s,blob)
    if reset:
        return {},{}
    recalls=defaultdict(list)
    for r in csv.DictReader(io.StringIO(git(repo,"cat-file","blob",blob).decode("utf-8-sig")),delimiter="\t"):
        n=int(r["list"])
        if n not in blocks:
            continue
        if r["trial_type"]=="WORD":
            durations=blocks[n].setdefault("durations",[0.]*12)
            try:
                durations[int(r["serialpos"])-1]=float(r["duration"])
            except ValueError:
                pass
        elif r["trial_type"] in ("REC_START","REC_END","REC_WORD"):
            if (r["subject"],int(r["session"]),r["experiment"])!=(p,s,"FR1"):
                raise ValueError("Mismatched recall source")
            recalls[n].append((r["trial_type"],float(r["onset"]),r["item_name"].strip().upper()))
    return blocks,recalls


def split_lists(records):
    ordered=sorted(records,key=lambda r:(r[0],r[1]))
    best=None
    for cut in range(8,len(ordered)-3):
        early,late=ordered[:cut],ordered[cut:]
        if max(r[2] for r in early)>=late[0][0]:
            continue
        halves=(early,late)
        vocab=[{w for _,_,_,words,_ in side for w in words} for side in halves]
        train,test=[balanced_side([c for r in side for c in r[-1]],blocked)[:8]
                    for side,blocked in zip(halves,reversed(vocab))]
        if len(train)==8 and len(test)>=4 and (best is None or len(test)>len(best["test"])):
            best=dict(train=train,test=test)
            if len(test)==8:
                break
    return best


def make_plan(repo,rep_repo,prior):
    tree=blob_index(repo,REV)
    visits=defaultdict(dict)
    for path,blob in tree.items():
        m=TABLE.fullmatch(path)
        if m:
            visits[m[1]][int(m[2])]=blob
    rep_ids={m[1] for path in blob_index(rep_repo,REP_REV) for m in [REP_EVENTS.fullmatch(path)] if m}
    single={p for p,ss in visits.items() if len(ss)==1}
    old_lists,old_words=defaultdict(set),defaultdict(set)
    for group in prior.values():
        for q in group:
            for side in ("forward","reverse"):
                person,n,_=q[side]
                old_lists[person].add(n)
                old_words[person].update(q["words"])
    plan={}
    tally=Counter()
    for p in sorted(single-rep_ids):
        s,blob=next(iter(visits[p].items()))
        stem=prefix(p,s)+"_acq-bipolar"
        if not all(stem+end in tree for end in ("_channels.tsv","_ieeg.edf","_ieeg.json")):
            tally["no_bipolar_record"]+=1
            continue
        blocks,recalls=blocks_and_reports(repo,p,s,blob)
        seen={tuple(blocks[n]["words"]) for n in old_lists[p] if n in blocks}
        records=[]
        for n,b in sorted(blocks.items()):
            words=b["words"]
            seq=tuple(words)
            if n in old_lists[p] or seq in seen:
                continue
            seen.add(seq)
            options=[]
            for i,j in report_pairs(b,recalls[n],old_words[p],presentations=1):
                if clean_window(b,i) and clean_window(b,j):
                    q=[s,n,i,j]
                    key=digest(json_bytes(["exo-fr-report-dose-v1",p,q]))
                    options.append((key,(words[i],words[j]),q))
            if options:
                records.append((b["times"][0],n,b["times"][-1],words,options))
        chosen=split_lists(records)
        if chosen:
            plan[p]=chosen
            tally["selected"]+=1
        else:
            tally["insufficient_matched_split"]+=1
    return plan,dict(fr1_event_ids=len(visits),repfr1_event_ids=len(rep_ids),shared_ids=len(set(visits)&rep_ids),
                     single_visit_ids=len(single),single_visit_shared_ids=len(single&rep_ids),eligibility=dict(tally),
                     included_with_prior_behavioral_question=sum(bool(old_lists[p]) for p in plan))


def score_sizes(training,test):
    results={}
    for size in (2,4):
        values=[]
        for group in combinations(range(4),size//2):
            indices=[k for j in group for k in (2*j,2*j+1)]
            values.append(classify(training[indices,:,1],test[:,1]))
        results[str(size)]=np.stack(values,axis=1).tolist()
    return results


def prepare(repo,plan,cache,workers):
    tree=blob_index(repo,REV)
    versions={k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX_REV).items() if k.endswith(".edf.log.rmet")}
    def one(p):
        q=plan[p]
        train,held=slots(q["train"]),ordered_slots(q["test"])
        s=train[0][0]
        if any(t!=s for t,_,_ in train+held):
            raise ValueError("Unexpected second session")
        row=dict(person=p)
        e=None
        try:
            e,fs,_=session_reader(repo,tree,versions,cache,p,s)
            blocks,_=blocks_and_reports(repo,p,s,tree[prefix(p,s)+"_events.tsv"])
            fit,a=features(e,fs,blocks,[(n,k) for _,n,k in train])
            test,b=features(e,fs,blocks,[(n,k) for _,n,k in held])
            good=a & b
            if good.sum()<4:
                raise Unusable("insufficient_good_electrodes")
            x=fit[:,:,good,:].reshape(8,2,2,int(good.sum()),5)
            y=test[:,:,good,:]
            main=decisions(x,y)
            trpos=np.array([k/11 for _,_,k in train]).reshape(8,2,1,1)
            tepos=np.array([k/11 for _,_,k in held]).reshape(-1,1,1)
            position=classify(trpos,tepos)
            row.update(status="usable",channels=int(good.sum()),scores=np.column_stack((main,position)).tolist(),
                       reduced=score_sizes(x,y))
        except Unusable as err:
            row["status"]=str(err)
        if e is not None:
            row["receipt"]=dict(spec=e.source.spec,parts=e.source.parts)
        return row
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one,sorted(plan)))


def paired_credit(scores, indices):
    # Average accuracy across fits; averaging decision scores would be a different model.
    return sum(float(np.mean([win(float(v)) for v in np.atleast_1d(scores[j]-scores[i])])) for i,j in indices)


def evaluate(plan,ledger):
    if [r["person"] for r in ledger]!=sorted(plan):
        raise ValueError("Ledger does not match plan")
    counts=defaultdict(list)
    totals=Counter()
    people=queries=0
    for r in ledger:
        if r["status"]!="usable":
            continue
        test=plan[r["person"]]["test"]
        held=ordered_slots(test)
        index={e:k for k,e in enumerate(held)}
        x=np.asarray(r["scores"])
        if len(index)!=len(held) or x.shape!=(len(held),5):
            raise ValueError("Incomplete or duplicate test events")
        pairs=[(index[s,n,i],index[s,n,j]) for s,n,i,j in test]
        methods={"train8":x[:,0],"pre":x[:,1],"position":x[:,4]}
        for size,nfit in ((2,4),(4,6)):
            z=np.asarray(r["reduced"][str(size)])
            if z.shape!=(len(held),nfit):
                raise ValueError("Missing nested training comparisons")
            methods[f"train{size}"]=z
        for name,matrix in methods.items():
            correct=paired_credit(matrix,pairs)
            counts[name].append(correct/len(pairs))
            totals[name]+=correct
        onset=sum(win(-a)+win(b) for a,b in x[:,2:4])
        totals["onset"]+=onset
        counts["onset"].append(onset/(4*len(test)))
        people+=1
        queries+=len(test)
    if not people:
        return dict(people=0,gate=False)
    metrics={k:dict(credit=totals[k],decisions=queries*(4 if k=="onset" else 1),
                    mean=float(np.mean(v)),interval=ci(v)) for k,v in counts.items()}
    a=np.array(counts["train8"])
    checks={}
    for k,d in (("chance",a-.5),("pre",a-counts["pre"]),("position",a-counts["position"]),
                ("more_training",a-counts["train2"]),("onset_chance",np.array(counts["onset"])-.5)):
        checks[k]=dict(**comparison(d.tolist()),interval=ci(d))
    def passed(k):
        return checks[k]["p"]<=.05 and checks[k]["difference"]>0
    return dict(people=people,queries=queries,methods=metrics,comparisons=checks,
                gate=people>=20 and all(passed(k) for k in ("chance","pre","position")),
                training_gain=people>=20 and passed("more_training"))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("repo","rep_repo","old_plan","output")),("prepare",("repo","plan","cache","output")),
                      ("score",("plan","ledger"))):
        p=sub.add_parser(cmd)
        for name in names:
            p.add_argument(name,type=Path)
        if cmd=="prepare":
            p.add_argument("--workers",type=int,default=8)
    args=parser.parse_args()
    if args.cmd=="plan":
        prior=verified(args.old_plan,DOCS/"fr-order-lock.json","plan_sha256")
        result,info=make_plan(args.repo,args.rep_repo,prior)
        info.update(revision=REV,repfr_revision=REP_REV,plan_sha256=digest(json_bytes(result)),people=len(result),
                    train_pairs=sum(len(v["train"]) for v in result.values()),test_pairs=sum(len(v["test"]) for v in result.values()))
    else:
        plan=verified(args.plan,DOCS/"fr-report-dose-plan.json","plan_sha256")
        if args.cmd=="score":
            ledger=verified(args.ledger,DOCS/"fr-report-dose-features.json","ledger_sha256")
            print(json.dumps(evaluate(plan,ledger),sort_keys=True,indent=2))
            return
        result=prepare(args.repo,plan,args.cache,args.workers)
        info=dict(revision=REV,annex_revision=ANNEX_REV,plan_sha256=digest(json_bytes(plan)),
                  ledger_sha256=digest(json_bytes(result)),coverage=dict(Counter(r["status"] for r in result)))
    args.output.write_bytes(json_bytes(result))
    print(json.dumps(info,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
