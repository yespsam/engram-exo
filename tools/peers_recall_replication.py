"""Repeat the frozen PEERS decoder on people outside the original strict cohort."""
import argparse
import json
from pathlib import Path

import numpy as np

from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.peers_personal_recall import REV
from tools.peers_recall_blind import predict, study_rows
from tools.peers_recall_blind_audit import audit
from tools.peers_recall_blind_score import score
from tools.peers_recall_epoch_check import check_selected
from tools.peers_recall_questions import build
from tools.repfr_word_audit import require

NAME = "peers-recall-replication"
GROUP = "same_order_new"


def read(path):
    return json.loads(path.read_bytes())


def verified(path,expected):
    data = read(path)
    require(digest(json_bytes(data))==expected,"Commitment differs for "+path.name)
    return data


def lock(stage):
    return read(DOCS/(NAME+"-"+stage+".json"))


def select(plan,previous):
    strict = {r["person"] for r in plan["matched_position_and_latency"]}
    require(strict==set(previous["training"])=={q["person"] for q in previous["questions"]},"Previous cohort differs")
    all_rows = plan["same_order"]
    require(len(all_rows)==len({r["person"] for r in all_rows}) and strict<={r["person"] for r in all_rows},
            "Invalid same-order roster")
    return [r for r in all_rows if r["person"] not in strict]


def describe(repo,rows):
    bins,delays,steps = [],[],[]
    for row in rows:
        words = sorted(q["word"] for q in row["targets"])
        positions,times = [],[]
        for q in row["targets"]:
            stem = q["path"].rsplit("_eeg.",1)[0]
            events = [r for r in study_rows(git(repo,"show",REV+":"+stem+"_events.tsv")) if r["trial"]==str(q["list"])]
            presented = [r["item_name"] for r in sorted((r for r in events if r["trial_type"]=="WORD"),
                                                         key=lambda r:int(r["sample"]))]
            starts = [int(r["sample"]) for r in events if r["trial_type"]=="REC_START"]
            require(len(starts)==1 and len(set(presented))==len(presented)==24,"Wrong list layout")
            positions.append([presented.index(w) for w in words])
            times.append(q["lag_ms"])
        a,b = positions
        require((a[0]<a[1])==(b[0]<b[1]),"Candidate order changed")
        bins.append(all(p//6==q//6 for p,q in zip(a,b)))
        steps.append(max(abs(p-q) for p,q in zip(a,b)))
        delays.append(abs(times[0]-times[1]))
    return dict(both_words_in_same_quarters=sum(bins),latencies_within_one_second=sum(t<=1000 for t in delays),
                both_conditions=sum(b and t<=1000 for b,t in zip(bins,delays)),
                median_largest_position_change=float(np.median(steps)),median_latency_difference_ms=float(np.median(delays)))


def run(stage,source,out,workers):
    repo,cache = source/"metadata",source/"cache"
    out.mkdir(exist_ok=True,parents=True)
    if stage=="plan":
        inventory = read(DOCS/"peers-concrete-recall-inventory.json")
        prior = read(DOCS/"peers-recall-questions.json")
        full = verified(source/"word-plan.json",inventory["selected_sha256"])
        previous = verified(source/"inputs.json",prior["input_sha256"])
        rows = select(full,previous)
        require(len(rows)==inventory["groups"]["same_order"]["people"]-prior["people"]==58,"Unexpected selection")
        data = {GROUP:rows}
        (out/"plan.json").write_bytes(json_bytes(data))
        return dict(plan_sha256=digest(json_bytes(data)),source_plan_sha256=inventory["selected_sha256"],
                    previous_input_sha256=prior["input_sha256"],people=len(rows),questions=2*len(rows),
                    previously_scored_people=0,matching=describe(repo,rows))
    if stage=="prepare":
        plan_lock = lock("plan")
        plan = verified(out/"plan.json",plan_lock["plan_sha256"])
        receipts,quality = check_selected(repo,cache,plan[GROUP],workers,plan_lock["plan_sha256"],typed_labels=True)
        require(quality["minimum_common_channels"]>=4,"Insufficient common EEG channels")
        inputs,key,seal = build(plan,receipts,plan_lock["plan_sha256"],quality["receipt_sha256"],group=GROUP)
        for file,obj in (("inputs",inputs),("key",key),("epoch-receipts",receipts)):
            (out/(file+".json")).write_bytes(json_bytes(obj))
        return dict(**seal,quality=quality)
    questions = lock("questions")
    if stage=="score":
        seal = lock("predictions")
        rows = verified(out/"predictions.json",seal["ledger_sha256"])
        require(seal["input_sha256"]==questions["input_sha256"] and len(rows)==questions["questions"]==seal["questions"]
                and len({r["person"] for r in rows})==questions["people"]==seal["people"],"Incomplete sealed roster")
        key = verified(out/"key.json",questions["key_sha256"])
        return dict(**score(rows,key),ledger_sha256=seal["ledger_sha256"],key_sha256=questions["key_sha256"])
    inputs = verified(out/"inputs.json",questions["input_sha256"])
    if stage=="audit":
        return audit(repo,cache,inputs,read(out/"predictions.json"),read(out/"evidence.json"),seal=lock("predictions"))
    rows,evidence = predict(repo,cache,inputs,workers)
    require(len(rows)==questions["questions"] and len(inputs["training"])==questions["people"],"Incomplete prediction")
    for name,obj in (("predictions",rows),("evidence",evidence)):
        (out/(name+".json")).write_bytes(json_bytes(obj))
    return dict(ledger_sha256=digest(json_bytes(rows)),evidence_sha256=digest(json_bytes(evidence)),
                input_sha256=questions["input_sha256"],people=questions["people"],questions=len(rows))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("plan","prepare","predict","audit","score"))
    parser.add_argument("source",type=Path)
    parser.add_argument("out",type=Path)
    parser.add_argument("--workers",type=int,default=10)
    a = parser.parse_args()
    print(json.dumps(run(a.stage,a.source,a.out,a.workers),sort_keys=True,indent=2))
