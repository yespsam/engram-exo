"""Count previously held-out people with a reversing target word and a stable control word."""
import argparse
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

from tools.fr_onset import verified
from tools.fr_order import REV
from tools.fr_order_neural import DOCS
from tools.fr_same_word_report_inventory import eligible_maps, sources_and_exclusions


def directions(a,b):
    shared = [(a[w],b[w]) for w in a.keys() & b.keys() if a[w][1:4]==b[w][1:4]]
    controls = [(x,y) for x,y in shared if x[-1]==y[-1]]
    targets = [(x,y) for x,y in shared if x[-1]!=y[-1]]
    eligible = {x[-1] for x,y in targets if any(x[0]!=u[0] and y[0]!=v[0] for u,v in controls)}
    return bool(targets),eligible


def inventory(repo,rep,root,prior):
    excluded = {q["person"] for q in prior["targets"]}
    sources,rep_ids = sources_and_exclusions(repo,rep)
    people = Counter()
    pairs = 0
    for p,maps in eligible_maps(repo,root,sources,rep_ids):
        if p in excluded:
            continue
        has_target = False
        possible = set()
        for a,b in combinations(maps.values(),2):
            target,options = directions(a,b)
            has_target |= target
            if options:
                pairs += 1
                possible.update(options)
        people["target"] += int(has_target)
        if possible:
            key = "either" if len(possible)==2 else ("early_only" if 1 in possible else "late_only")
            people[key] += 1
    early,late,either = (people[k] for k in ("early_only","late_only","either"))
    # Each person contributes at most one question. Participants eligible in both directions can fill either stratum.
    balanced = 2*min((early+late+either)//2,early+either,late+either)
    return dict(revision=REV,excluded_previous_test_people=len(excluded),remaining_with_target=people["target"],
                people_with_stable_control=early+late+either,visit_pairs=pairs,early_only=early,
                late_only=late,either_direction=either,max_balanced_one_question_per_person=balanced)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("repo","rep_repo","root","plan"):
        parser.add_argument(k,type=Path)
    a=parser.parse_args()
    prior=verified(a.plan,DOCS/"fr-same-word-report-plan.json","plan_sha256")
    print(json.dumps(inventory(a.repo,a.rep_repo,a.root,prior),sort_keys=True,indent=2))
