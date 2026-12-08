"""Open the separately sealed key only after verifying the public prediction seal."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from tools.fr_onset import ci
from tools.fr_order import digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.repfr_word_audit import require


def swap_p(deltas):
    distribution = Counter({0:1})
    for d in deltas:
        updated = Counter()
        for k,count in distribution.items():
            updated[k+d]+=count
            updated[k-d]+=count
        distribution = updated
    observed = sum(deltas)
    return sum(count for k,count in distribution.items() if k>=observed)/sum(distribution.values())


def score(rows,key):
    ids = [r["id"] for r in rows]
    require(len(rows)==len(set(ids))==len(key) and set(ids)==set(key),"Wrong scoring roster")
    counts = Counter(dict(both_correct=0,behavior_only=0,eeg_added_only=0,both_wrong=0))
    people = defaultdict(list)
    for r in rows:
        answer = key[r["id"]]
        require(all(type(n) is int and n in (0,1) for n in (answer,r["behavior"],r["combined"])),"Invalid choice")
        a,b = int(answer==r["behavior"]),int(answer==r["combined"])
        counts[("both_wrong","eeg_added_only","behavior_only","both_correct")[2*a+b]]+=1
        people[r["person"]].append((a,b))
    require(all(len(v)==2 for v in people.values()),"Expected two questions per person")
    base = [sum(a for a,b in v) for v in people.values()]
    combined = [sum(b for a,b in v) for v in people.values()]
    deltas = [b-a for a,b in zip(base,combined)]
    p = swap_p(deltas)
    return dict(people=len(people),questions=len(rows),behavior_correct=sum(base),combined_correct=sum(combined),
                paired_counts=dict(counts),net_questions=sum(deltas),
                net_proportion=sum(deltas)/len(rows),net_proportion_ci95=ci(np.asarray(deltas)/2),
                one_sided_person_swap_p=p,people_by_net_questions={str(i):deltas.count(i) for i in range(-2,3)},
                passes_positive_gate=sum(deltas)>0 and p<=.05)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger",type=Path)
    parser.add_argument("key",type=Path)
    args = parser.parse_args()
    lock = json.loads((DOCS/"peers-recall-blind-predictions.json").read_bytes())
    initial = json.loads((DOCS/"peers-recall-questions.json").read_bytes())
    rows = json.loads(args.ledger.read_bytes())
    require(digest(json_bytes(rows))==lock["ledger_sha256"] and lock["input_sha256"]==initial["input_sha256"]
            and len(rows)==lock["questions"]==initial["questions"]==46 and
            len({r["person"] for r in rows})==lock["people"]==initial["people"]==23,"Published predictions differ")
    answers = json.loads(args.key.read_bytes())
    require(digest(json_bytes(answers))==initial["key_sha256"],"Sealed answers differ")
    print(json.dumps(dict(**score(rows,answers),ledger_sha256=lock["ledger_sha256"],key_sha256=initial["key_sha256"]),
                     sort_keys=True,indent=2))
