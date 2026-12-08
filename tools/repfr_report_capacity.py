"""Upper bound on independent oral-report replication using only untouched lists and targets."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from tools.fr_onset import verified
from tools.fr_order_neural import DOCS
from tools.repfr_report import clean_window
from tools.repfr_report_inventory import remaining_visits, report_pairs
from tools.repfr_word import REV


def capacity(repo,previous,state,current):
    visits=list(remaining_visits(repo,previous,state))
    lists={(p,s,n):b for p,s,blocks,_,_ in visits for n,b in blocks.items()}
    used=set()
    blocked=defaultdict(set)
    for p,split in current.items():
        for side in ("train","test"):
            for s,n,i,j in split[side]:
                used.add((p,s,n))
                words=lists[p,s,n]["words"]
                blocked[p].update((words[i],words[j]))
    count=Counter()
    for p,s,blocks,recall,omit in visits:
        for n,b in blocks.items():
            if (p,s,n) in used:
                continue
            if any(clean_window(b,i) and clean_window(b,j)
                   for i,j in report_pairs(b,recall[n],omit|blocked[p])):
                count[p]+=1
    return dict(revision=REV,untouched_lists=len(lists)-len(used),candidate_lists=sum(count.values()),
                people_with_candidates=len(count),max_lists_per_person=max(count.values(),default=0),
                people_upper_bound_for_8_train_4_test=sum(n>=12 for n in count.values()),
                people_upper_bound_for_4_train_2_test=sum(n>=6 for n in count.values()))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("repo","prior","state","current"):
        parser.add_argument(k,type=Path)
    args=parser.parse_args()
    inputs=[verified(path,DOCS/file,"plan_sha256") for path,file in
            ((args.prior,"repfr-word-plan.json"),(args.state,"repfr-state-plan.json"),(args.current,"repfr-report-plan.json"))]
    print(json.dumps(capacity(args.repo,*inputs),sort_keys=True,indent=2))
