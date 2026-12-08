"""Inventory identical-position, identical-word report reversals using fresh FR1 lists."""
import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from tools.fr_neural_wave import blob_index
from tools.fr_onset import exclude_prior, verified
from tools.fr_order import REV
from tools.fr_order_neural import DOCS
from tools.fr_report_dose import blocks_and_reports
from tools.fr_visible import prefix
from tools.fr_within_order import repeated_sources
from tools.repfr_report import clean_window
from tools.repfr_report_inventory import valid_reports
from tools.repfr_word import EVENTS as REP_EVENTS, REV as REP_REV


def eligible_maps(repo,root,sources,rep_ids):
    omit=exclude_prior(root,sources)
    onset=verified(root/"fr-onset/plan.json",DOCS/"fr-onset-plan.json","plan_sha256")
    wave=verified(root/"fr-wave-word/plan.json",DOCS/"fr-wave-word-plan.json","plan_sha256")
    for p,rec in onset.items():
        for s,slots in zip(rec["sessions"],rec["slots"]):
            omit[p][s].update(n for n,_ in slots)
    for p,rec in wave.items():
        for q in rec["items"]:
            for s,k in zip(rec["sessions"],("source","query")):
                omit[p][s].update(n for n,_ in q[k])
    tree=blob_index(repo,REV)
    for p,sessions in sorted(sources.items()):
        if p in rep_ids:
            continue
        visits={}
        seen=set()
        for s,blob in sorted(sessions.items()):
            blocks,recall=blocks_and_reports(repo,p,s,blob)
            seen.update(tuple(blocks[n]["words"]) for n in omit[p][s] if n in blocks)
            stem=prefix(p,s)+"_acq-bipolar"
            if all(stem+suffix in tree for suffix in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
                visits[s]=(blocks,recall)
        maps={}
        for s,(blocks,recall) in visits.items():
            counts=Counter(w for b in blocks.values() for w in b["words"])
            events={}
            for n,b in sorted(blocks.items()):
                seq=tuple(b["words"])
                fresh=n not in omit[p][s] and seq not in seen
                seen.add(seq)
                if not fresh:
                    continue
                reports=valid_reports(b,recall[n])
                if reports is None:
                    continue
                for k,w in enumerate(seq):
                    if counts[w]==1 and clean_window(b,k) and reports[w] in (0,1):
                        events[w]=(n,k,b["durations"][k],b["language"],reports[w])
            maps[s]=events
        yield p,maps


def candidates(a,b):
    directions=[[],[]]
    for word in sorted(a.keys() & b.keys()):
        x,y=a[word],b[word]
        if x[1:4]==y[1:4] and x[-1]!=y[-1]:
            directions[x[-1]].append(word)
    pairs=[(u,v) for u in directions[0] for v in directions[1]
           if a[u][0]!=a[v][0] and b[u][0]!=b[v][0]]
    return sum(map(len,directions)),pairs


def sources_and_exclusions(repo,rep_repo):
    rep_ids={m[1] for path in blob_index(rep_repo,REP_REV) for m in [REP_EVENTS.fullmatch(path)] if m}
    return repeated_sources(repo),rep_ids


def inventory(repo,rep_repo,root):
    sources,rep_ids=sources_and_exclusions(repo,rep_repo)
    people,balanced=set(),set()
    contrasts=paired_visits=0
    for p,maps in eligible_maps(repo,root,sources,rep_ids):
        for a,b in combinations(maps.values(),2):
            count,pairs=candidates(a,b)
            if count:
                people.add(p)
                contrasts+=count
            if pairs:
                balanced.add(p)
                paired_visits+=1
    return dict(revision=REV,multisession_ids=len(sources),screened_ids=len(set(sources)-rep_ids),
                people_with_contrast=len(people),word_by_visit_pair_contrasts=contrasts,
                people_with_opposite_words=len(balanced),visit_pairs_with_opposite_words=paired_visits)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("repo","rep_repo","previous_root"):
        parser.add_argument(name,type=Path)
    args=parser.parse_args()
    print(json.dumps(inventory(args.repo,args.rep_repo,args.previous_root),sort_keys=True,indent=2))
