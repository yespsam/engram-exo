"""Prospective third-session replication of the frozen single-cue EEG tie breaker."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools import pal_single as single
from tools import pal_single_signal as signal

DESIGN = single.pal.DOCS / "pal-tie-confirm-design.json"
LEDGER = single.pal.DOCS / "pal-tie-confirm-banks.json"
SESSIONS = (0,2)


def register(data):
    tasks, design = single.enroll(data, test_session=2)
    for p,(old,new,lists,_,items,_) in tasks.items():
        counts = single.position_counts(old)
        ties = []
        for i,options in items:
            t = new[i]
            scores = single.position_rule(counts,lists[t.number],t,options)
            leaders = scores==scores.max()
            if leaders.sum()>1:
                matched = [j for j,x in enumerate(new)
                           if x.number!=t.number and x.query==t.query and x.bin==t.bin]
                names = [w for w,win in zip(options,leaders) if win]
                ties.append((i,names,matched))
        design[p].update(tied=len(ties), matched=sum(bool(row[2]) for row in ties),
                         ties_sha256=single.dyad.digest(ties))
    return tasks,design


def sensitivity(participants):
    rows = [r for r in participants.values() if r["tied"]]
    if not rows:
        return dict(positive=0,negative=0,unchanged=0)
    gains = np.array([r["delta"] for r in rows])
    all_rows = [r for r in participants.values() if r["eligible"]]
    complete_gains = np.array([r["delta"] for r in all_rows])
    sizes = np.array([r["eligible"] for r in all_rows])
    # Resample whole people, then calculate the pooled change per eligible trial.
    draws = np.random.default_rng(20261208).integers(len(sizes),size=(20_000,len(sizes)))
    effects = 100*complete_gains[draws].sum(axis=1)/sizes[draws].sum(axis=1)
    low,high = np.percentile(effects,[2.5,97.5])
    removed = gains.sum()-gains
    return dict(positive=int((gains>1e-12).sum()), negative=int((gains< -1e-12).sum()),
                unchanged=int((abs(gains)<=1e-12).sum()), leave_one_out_min=float(removed.min()),
                leave_one_out_max=float(removed.max()), leave_one_out_positive=int((removed>1e-12).sum()),
                bootstrap_percentage_points=[float(low),float(high)])


def run(root):
    tasks,design = register(root/"data")
    if design != json.loads(DESIGN.read_text()):
        raise ValueError("Third-session eligibility, ties or comparison clocks changed")
    ledger = single.freeze(root,design,test_session=2)
    if ledger != json.loads(LEDGER.read_text()):
        raise ValueError("Third-session input image changed")
    legacy = json.loads(single.LEDGER.read_text())
    participants,groups = {},{}
    for p,task in tasks.items():
        if not task[4]:
            continue
        if p in legacy and ledger[p][0] != legacy[p][0]:
            raise ValueError("First-session reference changed since discovery")
        banks = []
        for s in SESSIONS:
            trials,_,channels,_ = single.collect(root/"data",p,s)
            banks.append(signal.unpack(single.expected_path(root,p,s),p,s,trials,channels))
        rows,_,ties = single.score_person(task,banks)
        matched = sum("other_list" in v for _,v in ties)
        if len(ties)!=design[p]["tied"] or matched!=design[p]["matched"]:
            raise ValueError("Scored tie counts differ from the registration")
        original = sum(r["position"] for _,r in rows)
        before = sum(r["position"] for _,r in ties)
        after = sum(r["neural"] for _,r in ties)
        delta = after-before
        participants[p] = dict(eligible=len(rows),tied=len(ties),matched=matched,
                               original=original,combined=original+delta,
                               tie_original=before,tie_eeg=after,delta=delta,
                               decisions_sha256=single.dyad.digest(ties))
        groups[p] = ties
    comparisons = {}
    for ref in ("position","other_list"):
        if any(ref in row for group in groups.values() for _,row in group):
            comparisons[ref] = single.cross.summarize(groups,"neural",ref)
    original = sum(r["original"] for r in participants.values())
    combined = sum(r["combined"] for r in participants.values())
    eligible = sum(r["eligible"] for r in participants.values())
    passed = (len(comparisons)==2 and all(
        v["hits"]>v["reference_hits"] and v["balanced"]>v["reference_balanced"]
        and v["sign"]["p"]<=.05 for v in comparisons.values()))
    return dict(eligible=eligible, original=original, combined=combined,
                gain_percentage_points=100*(combined-original)/eligible if eligible else None,
                comparisons=comparisons, sensitivity=sensitivity(participants),
                participants=participants, passed=bool(passed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="verb",required=True)
    for name in ("enroll","seal","freeze","score"):
        sub = subparsers.add_parser(name)
        sub.add_argument("root",type=Path,help="Directory containing data/ and banks/")
        if name=="seal":
            sub.add_argument("edf_dir",type=Path)
            sub.add_argument("person",choices=single.dyad.people(single.THIRD_SOURCES))
            sub.add_argument("session",type=int,choices=SESSIONS)
    args = parser.parse_args()
    if args.verb=="enroll":
        result = register(args.root/"data")[1]
    elif args.verb=="freeze":
        result = single.freeze(args.root,json.loads(DESIGN.read_text()),test_session=2)
    elif args.verb=="seal":
        p,s = args.person,args.session
        trials,_,channels,fs = single.collect(args.root/"data",p,s)
        raw = single.expanded.source(args.edf_dir,p,"acq-bipolar_ieeg.edf",single.sources(p,s),session=s)
        result = signal.seal(raw,single.expected_path(args.root,p,s),p,s,trials,channels,fs)
    else:
        result = run(args.root)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
