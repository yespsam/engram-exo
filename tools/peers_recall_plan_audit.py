"""Check all selected reciprocal-word items against their pinned EEG event files."""
import argparse
import csv
import io
import json
from functools import lru_cache
from pathlib import Path

from tools.fr_neural_wave import blob_index
from tools.fr_order import digest, json_bytes
from tools.peers_personal_recall import REV, blobs
from tools.repfr_word_audit import require


def audit(repo,plan,summary):
    tree = blob_index(repo,REV)
    require(digest(json_bytes(plan))==summary["selected_sha256"],"Selection checksum differs")
    report = {}
    with blobs(repo) as read:
        @lru_cache(64)
        def native(p,s):
            stem = f"sub-{p}/ses-{s}/eeg/sub-{p}_ses-{s}_task-ltpFR2"
            rate = json.loads(read(tree[stem+"_eeg.json"]))["SamplingFrequency"]
            events = list(csv.DictReader(io.StringIO(read(tree[stem+"_events.tsv"]).decode("utf-8-sig")),delimiter="\t"))
            return stem,rate,events

        def event(p,q):
            stem,rate,events = native(p,q["session"])
            trial = [r for r in events if r["trial"]==str(q["list"])]
            study = sorted((r for r in trial if r["trial_type"]=="WORD"),key=lambda r:int(r["sample"]))
            speech = sorted((r for r in trial if r["trial_type"].startswith("REC_WORD")),key=lambda r:int(r["sample"]))
            starts = [int(r["sample"]) for r in trial if r["trial_type"]=="REC_START"]
            r = speech[0]
            require(len(starts)==1 and len(study)==24 and r["trial_type"]=="REC_WORD","Missing first word")
            require(r["item_name"]==q["word"] and int(r["sample"])==q["sample"] and rate==q["fs"],"First utterance differs")
            delay = (int(r["sample"])-starts[0])/rate
            require(abs(delay-q["lag_ms"]/1000)<=.002,"Latency differs")
            words = [r["item_name"] for r in study]
            require(len(set(words))==24 and words[q["position"]]==q["word"],"Study positions differ")
            if "path" in q:
                require(q["path"] in tree and q["path"] in (stem+"_eeg.edf",stem+"_eeg.bdf"),"EEG path differs")
            return words

        for level,rows in plan.items():
            require(len(rows)==len({r["person"] for r in rows}),"Duplicate participant")
            terms = set()
            for r in rows:
                p = r["person"]
                a,b = r["targets"]
                x,y = a["word"],b["word"]
                require(x!=y and a["session"]<b["session"],"Expected two different responses in ordered sessions")
                pa,pb = [[w.index(x),w.index(y)] for w in (event(p,a),event(p,b))]
                if level!="reciprocal":
                    require((pa[0]<pa[1])==(pb[0]<pb[1]),"Different order")
                if level=="matched_position_and_latency":
                    require([i//6 for i in pa]==[j//6 for j in pb] and abs(a["lag_ms"]-b["lag_ms"])<=1000,
                            "Position or timing differs")
                require(len(r["training"])==len({q["word"] for q in r["training"]})==8,"Training vocabulary differs")
                for q in r["training"]:
                    require(q["session"]<a["session"] and {x,y}.isdisjoint(event(p,q)),"Held word or visit in training")
                terms.update((x,y))
            expected = summary["groups"][level]
            require((len(rows),2*len(rows),len(terms))==(expected["people"],expected["test_responses"],
                    expected["different_test_words"]),"Public totals differ")
            report[level] = dict(people=len(rows),test_responses=2*len(rows),training_responses=8*len(rows))
    return dict(checked_against_native_events=report,selected_sha256=summary["selected_sha256"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo","plan","summary"):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.repo,json.loads(args.plan.read_bytes()),json.loads(args.summary.read_bytes())),sort_keys=True,indent=2))
