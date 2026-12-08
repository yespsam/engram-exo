"""Count unused lists with matched triply presented words with different later oral reports."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from tools.fr_neural_wave import blob_index
from tools.fr_onset import verified
from tools.fr_order_neural import DOCS, table
from tools.fr_visible import prefix
from tools.repfr_repeat_inventory import untouched_visits
from tools.repfr_word import REV, TASK


def valid_reports(block, recall):
    starts = [t for kind,t,_ in recall if kind=="REC_START"]
    ends = [t for kind,t,_ in recall if kind=="REC_END"]
    if len(starts)!=1 or len(ends)!=1 or not (block["times"][-1]+block["durations"][-1]<=starts[0]<ends[0]):
        return
    reports = Counter()
    for kind,time,w in recall:
        if kind=="REC_WORD":
            if not starts[0]<=time<=ends[0]:
                return
            reports[w]+=1
    return reports


def report_pairs(block, recall, omit, *, presentations=3):
    reports = valid_reports(block,recall)
    if reports is None:
        return
    slots = defaultdict(list)
    for k,w in enumerate(block["words"]):
        slots[w].append(k)
    choices = [(w,x[-1]) for w,x in slots.items() if len(x)==presentations and w not in omit]
    for (a,i),(b,j) in combinations(choices,2):
        if (len(a)==len(b) and abs(i-j)<=3 and block["durations"][i]==block["durations"][j]
                and {reports[a],reports[b]}=={0,1}):
            yield (i,j) if reports[b] else (j,i)


def eligible(block, recall, omit):
    return next(report_pairs(block,recall,omit),None) is not None


def remaining_visits(repo,prior,state):
    tree = blob_index(repo,REV)
    visits = list(untouched_visits(repo,prior))
    by_visit = {(p,s):lists for p,s,lists,_ in visits}
    state_words,used = defaultdict(set),set()
    for v in state:
        p,s = v["person"],v["session"]
        for side in ("train","test"):
            for pair in v[side]:
                for n,k in pair:
                    used.add((p,s,n))
                    state_words[p].add(by_visit[p,s][n]["words"][k])
    for p,s,lists,omit in visits:
        remaining={n:b for n,b in lists.items() if (p,s,n) not in used}
        if not remaining:
            continue
        recall=defaultdict(list)
        raw=table(repo,tree,prefix(p,s,TASK)+"_events.tsv")
        for row in csv.DictReader(io.StringIO(raw),delimiter="\t"):
            if row["trial_type"] in ("REC_START","REC_END","REC_WORD"):
                recall[int(row["list"])].append((row["trial_type"],float(row["onset"]),row["item_name"].strip().upper()))
        yield p,s,remaining,recall,omit|state_words[p]


def inventory(repo,prior,state):
    people,sessions=set(),set()
    total=found=0
    for p,s,remaining,recall,omit in remaining_visits(repo,prior,state):
        total+=len(remaining)
        for n,b in remaining.items():
            if eligible(b,recall[n],omit):
                people.add(p)
                sessions.add((p,s))
                found+=1
    return dict(revision=REV,unused_lists=total,matched_lists=found,people=len(people),sessions=len(sessions))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("repo","old_plan","state_plan"):
        parser.add_argument(k,type=Path)
    a=parser.parse_args()
    previous=verified(a.old_plan,DOCS/"repfr-word-plan.json","plan_sha256")
    current=verified(a.state_plan,DOCS/"repfr-state-plan.json","plan_sha256")
    print(json.dumps(inventory(a.repo,previous,current),indent=2,sort_keys=True))
