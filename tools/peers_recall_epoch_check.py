"""Verify both visual candidate epochs and the pre-speech epoch in every strict test list."""
import argparse
import csv
import io
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tools.fr_neural_wave import RangeReader, blob_index, raw_spec
from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.peers_personal_recall import REV
from tools.peers_recall_wave_check import ANNEX, read_window
from tools.repfr_word_audit import require


def check(repo,cache,plan,workers):
    lock = json.loads((DOCS/"peers-concrete-recall-inventory.json").read_bytes())
    require(digest(json_bytes(plan))==lock["selected_sha256"],"Test selection differs from public plan")
    return check_selected(repo,cache,plan["matched_position_and_latency"],workers,lock["selected_sha256"])


def check_selected(repo,cache,selected,workers,plan_hash,*,typed_labels=False):
    tree = blob_index(repo,REV)
    versions = {Path(p).name:v for p,v in blob_index(repo,ANNEX).items() if p.endswith(".log.rmet")}
    jobs = [(q,sorted(z["word"] for z in r["targets"])) for r in selected for q in r["targets"]]
    def one(job):
        q,words = job
        path = q["path"]
        stem,ext = path.rsplit("_eeg.",1)
        def rows(suffix):
            return csv.DictReader(io.StringIO(git(repo,"cat-file","blob",tree[stem+suffix]).decode("utf-8-sig")),delimiter="\t")
        trial = [r for r in rows("_events.tsv") if r["trial"]==str(q["list"])]
        study = sorted((r for r in trial if r["trial_type"]=="WORD"),key=lambda r:int(r["sample"]))
        spoken = min((r for r in trial if r["trial_type"].startswith("REC_WORD")),key=lambda r:int(r["sample"]))
        require(spoken["trial_type"]=="REC_WORD" and int(spoken["sample"])==q["sample"]
                and spoken["item_name"]==q["word"],"Unexpected first utterance")
        fs = q["fs"]
        require(len(study)==len({r["item_name"] for r in study})==24,"Study list changed")
        starts = [int(r["sample"]) for r in trial if r["trial_type"]=="REC_START"]
        require(len(starts)==1 and starts[0]+round(1.5*fs)<=q["sample"],"Pre-speech window outside recall")
        epochs = []
        for w in words:
            i = next(i for i,r in enumerate(study) if r["item_name"]==w)
            start = int(study[i]["sample"])
            after = int(study[i+1]["sample"]) if i<23 else starts[0]
            require(start+round(.65*fs)<after,"Encoding window overlaps next event")
            epochs.append((start,(.15,.65)))
        epochs.append((q["sample"],(-.75,-.25)))
        channels = {r["name"] for r in rows("_channels.tsv") if r["type"]=="EEG" and r["status"]=="good"
                    and abs(float(r["sampling_frequency"])-fs)<.001}
        spec = raw_spec(repo,tree,versions,path,dataset="ds004395")
        source = RangeReader(spec,cache)
        common = channels.copy()
        for start,offsets in epochs:
            if typed_labels:
                good = read_window(source,ext,fs,start,channels,offsets,signals=True).keys()
            else:
                good,_ = read_window(source,ext,fs,start,channels,offsets)
            common.intersection_update(good)
        return dict(spec=spec,parts=source.parts,epochs=epochs,common_channels=sorted(common),format=ext)
    with ThreadPoolExecutor(workers) as pool:
        records = list(pool.map(one,jobs))
    counts = [len(r["common_channels"]) for r in records]
    summary = dict(plan_sha256=plan_hash,receipt_sha256=digest(json_bytes(records)),
                   people=len(selected),test_lists=len(jobs),encoding_epochs=2*len(jobs),pre_speech_epochs=len(jobs),
                   formats=dict(Counter(r["format"] for r in records)),lists_with_common_channels=sum(n>0 for n in counts),
                   minimum_common_channels=min(counts,default=0),maximum_common_channels=max(counts,default=0))
    return records,summary


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repo","cache","plan","receipts"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--workers",type=int,default=8)
    args = parser.parse_args()
    records,summary = check(args.repo,args.cache,json.loads(args.plan.read_bytes()),args.workers)
    args.receipts.write_bytes(json_bytes(records))
    print(json.dumps(summary,sort_keys=True,indent=2))
