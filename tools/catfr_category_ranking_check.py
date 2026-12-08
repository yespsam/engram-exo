"""Independently repeat the frozen same-person category ranking in remaining catFR1 participants."""
import argparse
import json
from collections import Counter,defaultdict
from pathlib import Path

import numpy as np

from tools.catfr_first_category import REV,TABLE
from tools.catfr_personal_calibration import make_pairs,previous_people,previous_plan,repo_path,visit_data
from tools.catfr_visible_category import balanced,evaluate,prepare,rank,word_split
from tools.fr_neural_wave import blob_index
from tools.fr_onset import verified
from tools.fr_order import digest,git,json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_visible import comparison,prefix,win


def make_plan(root):
    prior=previous_plan(root,"catfr-visible-category","catfr-visible-category")
    calibrated=previous_plan(root,"catfr-personal-calibration","catfr-personal-calibration")
    old=previous_people(root)|{q["person"] for q in calibrated}
    repo=repo_path(root,"catFR1")
    tree=blob_index(repo,REV)
    lex=json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    split=word_split(lex)
    options=defaultdict(dict)
    for path,blob in tree.items():
        m=TABLE.fullmatch(path)
        if not m or m[1] in old:
            continue
        p,s=m[1],int(m[2])
        stem=prefix(p,s,"catFR1")+"_acq-bipolar"
        if not all(stem+end in tree for end in ("_ieeg.edf","_ieeg.json","_channels.tsv")):
            continue
        blocks,first=visit_data(repo,blob,p,s,"catFR1",lex)
        fs=float(json.loads(git(repo,"cat-file","blob",tree[stem+"_ieeg.json"]))["SamplingFrequency"])
        for a,t,_ in make_pairs(blocks,split,fs,first)["test"]:
            pair=sorted([a,t])
            later=int(blocks[t[0]]["times"][t[1]]>blocks[a[0]]["times"][a[1]])
            h=rank("question",p,s,a[0],t[0],a[1])
            if later not in options[p] or h<options[p][later][0]:
                options[p][later]=(h,dict(person=p,session=s,slots=[list(v[:2]) for v in pair],
                                          words=[v[2] for v in pair],tool=pair.index(t),tool_later=later))
    held=balanced(options)
    plan=dict(train=prior["train"],test=held)
    return plan,dict(revision=REV,plan_sha256=digest(json_bytes(plan)),people_before_balance=len(options),
                     test_people=len(held),training_people=len(plan["train"]),tool_later=sum(q["tool_later"] for q in held))


def score(plan,ledger):
    result=evaluate(plan,ledger)
    delta=[]
    for q,r in zip(plan["test"],ledger["test"]):
        if r["status"]=="usable":
            x=np.asarray(r["scores"])
            d=x[q["tool"]]-x[1-q["tool"]]
            delta.append(win(d[0])-win(d[1]))
    c=comparison(delta)
    result["paired_post_vs_pre"]=c
    chance=result.get("comparisons",{}).get("paired_chance",{})
    result["ranking_gate"]=len(delta)>=20 and all(t["difference"]>0 and t["p"]<=.05 for t in (c,chance))
    return result


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="cmd",required=True)
    for cmd,names in (("plan",("root","output")),("prepare",("root","plan","cache","output")),("score",("plan","ledger"))):
        child=sub.add_parser(cmd)
        for name in names:
            child.add_argument(name,type=Path)
    a=parser.parse_args()
    if a.cmd=="plan":
        data,info=make_plan(a.root)
    else:
        plan=verified(a.plan,DOCS/"catfr-category-ranking-check-plan.json","plan_sha256")
        if a.cmd=="score":
            ledger=verified(a.ledger,DOCS/"catfr-category-ranking-check-features.json","ledger_sha256")
            print(json.dumps(score(plan,ledger),sort_keys=True,indent=2))
            raise SystemExit
        data=prepare(repo_path(a.root,"catFR1"),plan,a.cache,8)
        prior=verified(a.root/"catfr-visible-category/ledger.json",DOCS/"catfr-visible-category-features.json","ledger_sha256")
        if data["train"]!=prior["train"]:
            raise ValueError("Frozen training features or sources changed")
        info=dict(plan_sha256=digest(json_bytes(plan)),ledger_sha256=digest(json_bytes(data)),
                  coverage=dict(Counter(r["status"] for r in data["test"])))
    a.output.write_bytes(json_bytes(data))
    print(json.dumps(info,sort_keys=True,indent=2))
