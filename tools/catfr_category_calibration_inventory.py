"""Metadata coverage for independent earlier calibration and later category testing."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from tools.catfr_first_category import REV, TABLE
from tools.catfr_visible_category import study_blocks, visit_options, word_split
from tools.fr_neural_wave import blob_index
from tools.fr_onset import verified
from tools.fr_order import git
from tools.fr_order_neural import DOCS
from tools.fr_visible import prefix


def eligible_directions(blocks,p,s,split,fs):
    # At a cut, only complete earlier and later lists can contribute.
    ordered=sorted(blocks,key=lambda n:blocks[n]["times"][0])
    directions=set()
    for i in range(2,len(ordered)-1):
        before=ordered[:i]
        after=ordered[i:]
        if max(blocks[n]["times"][-1]+blocks[n]["durations"][-1] for n in before)>=blocks[after[0]]["times"][0]:
            continue
        calibration=visit_options({n:blocks[n] for n in before},p,s,"train",split,set(),fs)
        if calibration:
            directions.update(visit_options({n:blocks[n] for n in after},p,s,"test",split,set(),fs))
        if len(directions)==2:
            break
    return directions


def inventory(repo,root):
    prior=verified(root/"fr-same-word-report/plan.json",DOCS/"fr-same-word-report-plan.json","plan_sha256")
    control=verified(root/"fr-stable-control/plan.json",DOCS/"fr-stable-control-plan.json","plan_sha256")
    recall=verified(root/"catfr-first-category/plan.json",DOCS/"catfr-first-category-plan.json","plan_sha256")
    visual=verified(root/"catfr-visible-category/plan.json",DOCS/"catfr-visible-category-plan.json","plan_sha256")
    old=set(prior["donors"]) | {q["person"] for plan in (prior,control) for q in plan["targets"]}
    old.update(recall["donors"])
    old.update(q["person"] for pair in recall["pairs"] for q in pair)
    for qs in visual.values():
        old.update(q["person"] for q in qs)
    tree=blob_index(repo,REV)
    lex=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    split=word_split(lex)
    possible=defaultdict(set)
    screened=set()
    with_test_pair=set()
    with_reference_pair=set()
    visits=0
    for path,blob in tree.items():
        m=TABLE.fullmatch(path)
        if not m or m[1] in old:
            continue
        p,s=m[1],int(m[2])
        stem=prefix(p,s,"catFR1")+"_acq-bipolar"
        if not all(stem+end in tree for end in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
            continue
        screened.add(p)
        fs=float(json.loads(git(repo,"cat-file","blob",tree[stem+"_ieeg.json"]))["SamplingFrequency"])
        blocks=study_blocks(repo,blob,p,s,lex)
        if visit_options(blocks,p,s,"test",split,set(),fs):
            with_test_pair.add(p)
        if visit_options(blocks,p,s,"train",split,set(),fs):
            with_reference_pair.add(p)
        directions=eligible_directions(blocks,p,s,split,fs)
        if directions:
            possible[p].update(directions)
            visits+=1
    counts=Counter(tuple(sorted(v)) for v in possible.values())
    cap=2*min(len(possible)//2,counts[(0,)]+counts[(0,1)],counts[(1,)]+counts[(0,1)])
    return dict(revision=REV,independent_people_with_sources=len(screened),eligible_people=len(possible),
                independent_with_test_pair=len(with_test_pair),independent_with_reference_pair=len(with_reference_pair),
                eligible_visits=visits,tool_earlier_only=counts[(0,)],tool_later_only=counts[(1,)],
                either_order=counts[(0,1)],max_timing_balanced_people=cap)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo",type=Path)
    parser.add_argument("root",type=Path)
    a=parser.parse_args()
    print(json.dumps(inventory(a.repo,a.root),sort_keys=True,indent=2))
