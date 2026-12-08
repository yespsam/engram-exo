"""Package strict test epochs with a separate scoring key for a future decoder."""
import argparse
import json
from pathlib import Path

from tools.fr_order import digest, json_bytes
from tools.fr_order_neural import DOCS
from tools.repfr_word_audit import require


def build(plan,receipts,plan_hash,receipt_hash,group="matched_position_and_latency"):
    require(digest(json_bytes(plan))==plan_hash and digest(json_bytes(receipts))==receipt_hash,"Source seal differs")
    chosen = plan[group]
    require(len(receipts)==2*len(chosen),"Epoch roster differs")
    questions,key,train = [],{},{}
    for i,r in enumerate(chosen):
        p = r["person"]
        train[p] = r["training"]
        candidates = sorted(q["word"] for q in r["targets"])
        require(len(set(candidates))==2,"Ambiguous candidate set")
        for q,record in zip(r["targets"],receipts[2*i:2*i+2]):
            study1,study2,recall = record["epochs"]
            require(record["spec"]["path"]==q["path"] and recall[0]==q["sample"],"Epoch identity differs")
            item = digest(json_bytes(["peers-recall-question",p,q["session"],q["list"]]))
            require(item not in key,"Duplicate test list")
            key[item] = candidates.index(q["word"])
            questions.append(dict(id=item,person=p,session=q["session"],list=q["list"],fs=q["fs"],spec=record["spec"],
                                  common_channels=record["common_channels"],candidates=[
                                      dict(word=w,study_epoch=epoch) for w,epoch in zip(candidates,(study1,study2))],
                                  recall_epoch=recall))
    inputs = dict(training=train,questions=sorted(questions,key=lambda q:q["id"]))
    seal = dict(input_sha256=digest(json_bytes(inputs)),key_sha256=digest(json_bytes(key)),
                source_receipts_sha256=receipt_hash,people=len(chosen),questions=len(questions))
    return inputs,key,seal


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("plan","receipts","inputs","key"):
        parser.add_argument(name,type=Path)
    a = parser.parse_args()
    source = json.loads((DOCS/"peers-recall-epoch-check.json").read_bytes())
    inputs,key,seal = build(json.loads(a.plan.read_bytes()),json.loads(a.receipts.read_bytes()),
                            source["plan_sha256"],source["receipt_sha256"])
    a.inputs.write_bytes(json_bytes(inputs))
    a.key.write_bytes(json_bytes(key))
    print(json.dumps(seal,indent=2,sort_keys=True))
