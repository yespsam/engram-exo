"""Inventory reciprocal first recalls of the same two words in late PEERS sessions."""
import argparse
import json
from itertools import combinations
from pathlib import Path

from tools.fr_neural_wave import blob_index
from tools.fr_order import digest, json_bytes
from tools.peers_personal_recall import REV, key, read_pool, recordings

LEVELS = ("reciprocal","same_order","matched_position_and_latency")


def levels(a,b):
    x,y = a["word"],b["word"]
    if a["session"]==b["session"] or x==y or y not in a["words"] or x not in b["words"]:
        return []
    positions = [(q["words"].index(x),q["words"].index(y)) for q in (a,b)]
    (ax,ay),(bx,by) = positions
    result = ["reciprocal"]
    if (ax<ay)==(bx<by):
        result.append("same_order")
        if ax//6==bx//6 and ay//6==by//6 and abs(a["lag_ms"]-b["lag_ms"])<=1000:
            result.append("matched_position_and_latency")
    return result


def compact(q):
    return {k:q[k] for k in ("session","list","word","sample","fs","position","lag_ms")}


def select(person,visits,paths):
    dates = sorted(visits)
    cut = len(dates)//2
    early = [q for s in dates[:cut] for q in visits[s]]
    late = [q for s in dates[cut:] for q in visits[s]]
    candidates = dict.fromkeys(LEVELS,0)
    best,examples = {},{}
    for a,b in combinations(late,2):
        names = levels(a,b)
        if not names:
            continue
        for k in names:
            candidates[k]+=1
        held = {a["word"],b["word"]}
        h = digest(json_bytes(["peers-reciprocal-v1",person,key(a),key(b)]))
        competing = [k for k in names if k not in best or h<best[k]]
        if not competing:
            continue
        unique = {}
        for q in early:
            if held.isdisjoint(q["words"]):
                unique.setdefault(q["word"],q)
                if len(unique)==8:
                    break
        if len(unique)<8:
            continue
        for k in competing:
            best[k] = h
            examples[k] = dict(person=person,training=[compact(q) for q in unique.values()],targets=[
                dict(compact(q),path=paths[person,q["session"]]) for q in (a,b)])
    return candidates,examples


def inventory(repo,pool_path):
    tree = blob_index(repo,REV)
    pool,pool_hash = read_pool(repo,tree,pool_path)
    visits,paths,coverage = recordings(repo,tree,pool,{},all_words=True)
    selected = {k:[] for k in LEVELS}
    before = dict.fromkeys(LEVELS,0)
    pairs = dict.fromkeys(LEVELS,0)
    for p,v in sorted(visits.items()):
        counts,plans = select(p,v,paths)
        for k in LEVELS:
            before[k]+=counts[k]>0
            pairs[k]+=counts[k]
            if k in plans:
                selected[k].append(plans[k])
    groups = {}
    for k,rows in selected.items():
        targets = [q for r in rows for q in r["targets"]]
        groups[k] = dict(people_before_training_requirement=before[k],candidate_pairs_before_training_requirement=pairs[k],
                         people=len(rows),test_responses=len(targets),different_test_words=len({q["word"] for q in targets}))
    return selected,dict(dataset_revision=REV,word_pool_sha256=pool_hash,**coverage,
                         valid_first_responses=sum(len(rows) for v in visits.values() for rows in v.values()),
                         selected_sha256=digest(json_bytes(selected)),groups=groups)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("repo","pool","private_plan"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    selected,summary = inventory(args.repo,args.pool)
    args.private_plan.write_bytes(json_bytes(selected))
    print(json.dumps(summary,sort_keys=True,indent=2))
