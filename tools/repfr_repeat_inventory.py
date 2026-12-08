"""Count untouched RepFR1 sessions with disjoint matched first/second-presentation examples."""
import argparse
import json
from collections import defaultdict
from itertools import product
from pathlib import Path

from tools.fr_neural_wave import blob_index
from tools.fr_onset import verified
from tools.fr_order_neural import DOCS
from tools.fr_visible import prefix
from tools.repfr_word import EVENTS, REV, TASK, study_blocks


def two_pairs(lists, omit_words):
    by_cell = defaultdict(lambda:[[],[]])
    for n,block in lists.items():
        occurrences = defaultdict(list)
        for k,w in enumerate(block["words"]):
            occurrences[w].append(k)
        for w,positions in occurrences.items():
            if w in omit_words or len(positions)!=3:
                continue
            for which,k in enumerate(positions[:2]):
                cell = (k,len(w),block["durations"][k],block["pool"])
                by_cell[cell][which].append((n,w))
    choices = []
    for before,after in by_cell.values():
        for (n,a),(m,b) in product(before,after):
            if n==m or a==b:
                continue
            lists_used,words_used = {n,m},{a,b}
            if any(not (lists_used & old_lists or words_used & old_words) for old_lists,old_words in choices):
                return True
            choices.append((lists_used,words_used))
    return False


def untouched_visits(repo,plan):
    tree = blob_index(repo,REV)
    paths = defaultdict(dict)
    for path in tree:
        m = EVENTS.fullmatch(path)
        if m:
            paths[m[1]][int(m[2])] = path
    for p,ps in paths.items():
        visits = {}
        for s,path in ps.items():
            stem = prefix(p,s,TASK)+"_acq-bipolar"
            if all(stem+suffix in tree for suffix in ("_channels.tsv","_ieeg.edf","_ieeg.json")):
                visits[s] = study_blocks(repo,tree,path,p,s)
        omit_words,seen = set(),set()
        for group in plan.get(p,[]):
            for q in group:
                block = visits[q["session"]][q["list"]]
                seen.add(tuple(block["words"]))
                omit_words.update(block["words"][k] for k in q["slots"][0])
        for s,blocks in sorted(visits.items()):
            new = {}
            for n,block in sorted(blocks.items()):
                seq = tuple(block["words"])
                if seq not in seen:
                    new[n] = block
                seen.add(seq)
            yield p,s,new,omit_words


def inventory(repo,plan):
    eligible = set()
    sessions = total = 0
    for p,_,new,omit_words in untouched_visits(repo,plan):
        total += len(new)
        if two_pairs(new,omit_words):
            sessions+=1
            eligible.add(p)
    return dict(revision=REV,untouched_lists=total,people_with_two_pairs=len(eligible),
                sessions_with_two_pairs=sessions)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("repo",type=Path)
    p.add_argument("plan",type=Path)
    args=p.parse_args()
    plan=verified(args.plan,DOCS/"repfr-word-plan.json","plan_sha256")
    print(json.dumps(inventory(args.repo,plan),sort_keys=True,indent=2))
