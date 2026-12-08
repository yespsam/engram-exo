"""Replay the regional models from the original EDF byte receipts and contact tables."""
import argparse
import csv
import hashlib
import io
import json
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.stats import binomtest

from tools.catfr_first_category import REV
from tools.fr_onset import verified
from tools.fr_order_neural import DOCS
from tools.repfr_report_audit import fitted
from tools.repfr_state_audit import profile
from tools.repfr_word_audit import load_session, require

STUDY = "catfr-regional-category"
COHORTS = ("catfr-visible-category","catfr-category-ranking-check")


def replay(repo,cache,question,source,candidates):
    path = source["receipt"]["spec"]["path"]
    stem = path.removesuffix("_acq-bipolar_ieeg.edf")
    p,s = question["person"],question["session"]
    require(stem==f"sub-{p}/ses-{s}/ieeg/sub-{p}_ses-{s}_task-catFR1","EDF identity mismatch")
    native,fs,channels,bounds,read,labels = load_session(repo,cache,REV,source["receipt"],with_ids=True)
    anchors = []
    for (n,k),word in zip(question["slots"],question["words"]):
        real,sample,_,_ = native[n][k+1]
        require(real==word,"Event word mismatch")
        anchors.append(sample)
    contact_path = REV+":"+stem+"_space-MNI152NLin6ASym_electrodes.tsv"
    entry = subprocess.run(["git","-C",str(repo),"show",contact_path],capture_output=True)
    contacts = {}
    if entry.returncode==0:
        for r in csv.DictReader(io.StringIO(entry.stdout.decode("utf-8-sig")),delimiter="\t"):
            contacts[r["name"]] = (r["hemisphere"].strip().upper()+"/"+r["ind.region"].strip().lower())
    else:
        require(b"does not exist" in entry.stderr or b"exists on disk" in entry.stderr,"Cannot read contact table")
    profiles,tags = {},defaultdict(list)
    for ch in channels:
        raw = np.array([[read(ch,x+round(t*fs),round(.5*fs)) for t in (-.55,.15)] for x in anchors],float)
        floor,ceiling = bounds[ch]
        if (np.ptp(raw,axis=-1)==0).any() or (((raw<=floor)|(raw>=ceiling)).mean(-1)>.01).any():
            continue
        name = labels[ch][0]
        profiles[name] = profile(raw,fs)
        pairs = [(a,name[len(a)+1:]) for a in contacts if name.startswith(a+"-") and name[len(a)+1:] in contacts]
        if len(pairs)==1:
            a,b = pairs[0]
            if contacts[a]==contacts[b] and contacts[a] in candidates:
                tags[contacts[a]].append(name)
    def quartiles(names):
        return np.percentile([profiles[n] for n in names],(25,50,75),axis=0).transpose(1,2,0,3)
    glob = quartiles(profiles)
    require(len(profiles)==source["channels"] and np.allclose(glob,source["features"],atol=1e-8,rtol=0),
            "Global quartiles differ")
    return glob, {r:ns for r,ns in tags.items() if len(ns)>=4}, quartiles


def check_report(group, eligible, all_base, with_fallback, values, report):
    n = len(eligible)
    require((report["eligible"],report["planned"])==(n,len(all_base)),"Eligibility differs")
    require(2*sum(all_base)==report["full_global_credit"] and 2*sum(with_fallback)==report["combined_credit"],
            "Full-cohort accuracy differs")
    if not n:
        require(not report["gate"],"Unexpected pass")
        return
    for k,v in values.items():
        weight = 1 if k.startswith("paired") else 2
        m = report["methods"][k]
        require(abs(np.mean(v)-m["mean"])<1e-12 and abs(weight*sum(v)-m["credit"])<1e-12,"Rate differs")
    passed = group=="main" and n>=20
    for k,control in (("chance",.5),("global_pool",values["global"]),("pre",values["pre"]),("scrambled",values["shuffle"])):
        diff = np.asarray(values["post"])-control
        up,down = int((diff>0).sum()),int((diff<0).sum())
        p = binomtest(up,up+down,.5,alternative="greater").pvalue if up+down else 1.
        c = report["contrasts"][k]
        require((up,down,n-up-down)==(c["wins"],c["losses"],c["ties"]) and abs(p-c["p"])<1e-12
                and abs(diff.mean()-c["difference"])<1e-12,"Paired comparison differs")
        passed = passed and diff.mean()>0 and p<=.05
    require(bool(passed)==report["gate"],"Gate differs")


def audit(root):
    folder = root/STUDY
    plan = verified(folder/"plan.json",DOCS/(STUDY+"-plan.json"),"plan_sha256")
    ledger = verified(folder/"ledger.json",DOCS/(STUDY+"-features.json"),"ledger_sha256")
    result = json.loads((DOCS/(STUDY+"-result.json")).read_bytes())
    old = [verified(root/name/"ledger.json",DOCS/(name+"-features.json"),"ledger_sha256") for name in COHORTS]
    source = dict(train=old[0]["train"],main=old[0]["test"],check=old[1]["test"])
    raw = {}
    for group,qs in plan["groups"].items():
        for q,r in zip(qs,source[group]):
            require((q["person"],q["session"])==(r["person"],r["session"]),"Baseline source mismatch")
            raw[q["person"]] = replay(root/"catfr-first-category/ds004809",root/"catfr-first-category/cache",q,r,plan["regions"])
    train = plan["groups"]["train"]
    counts = Counter(r for q in train for r in raw[q["person"]][1])
    supported = {r:n for r,n in counts.items() if n>=10}
    require(supported==ledger["training_support"],"Training support differs")
    bank = defaultdict(dict)
    for group,qs in plan["groups"].items():
        for q,locked in zip(qs,ledger["groups"][group]):
            p = q["person"]
            glob,tags,quartiles = raw[p]
            members = {r:ns for r,ns in tags.items() if r in supported}
            require({r:len(ns) for r,ns in members.items()}==locked["region_channels"],"Channel membership differs")
            for seed in range(17):
                allocation = members
                if seed:
                    def key(name):
                        return hashlib.sha256(json.dumps([STUDY,seed,p,name],separators=(",",":")).encode()).digest()
                    names = iter(sorted([name for ns in members.values() for name in ns],key=key))
                    allocation = {r:[next(names) for _ in members[r]] for r in sorted(members)}
                bank[p][seed] = {r:quartiles(ns) for r,ns in allocation.items()}
    def classify_target(donors,x):
        a,b = [np.stack([v[t if tool else 1-t] for t,v in donors]) for tool in (False,True)]
        return np.column_stack([fitted(a[:,i],b[:,i],x[:,i]) for i in (1,0)])
    global_donors = [(q["tool"],raw[q["person"]][0]) for q in train]
    models = {(r,j):[(q["tool"],bank[q["person"]][j][r]) for q in train if r in bank[q["person"]][j]]
              for r in supported for j in range(17)}
    def hit(v):
        return .5 if -1e-10<=v<=1e-10 else float(v>0)
    errors = []
    tested = {}
    for group in ("main","check"):
        values = defaultdict(list)
        eligible,baseline,fallback = [],[],[]
        for q,row in zip(plan["groups"][group],ledger["groups"][group]):
            p,t = q["person"],q["tool"]
            def credits(scores,j=0):
                a,b = scores[1-t,j],scores[t,j]
                return (hit(-a)+hit(b))/2,hit(b-a)
            base = classify_target(global_donors,raw[p][0])
            errors.append(float(np.max(abs(base-row["global_scores"]))))
            v,paired = credits(base)
            baseline.append(v)
            if len(bank[p][0])<2:
                require("region_scores" not in row,"Incorrect regional coverage")
                fallback.append(v)
                continue
            eligible.append(p)
            predictions = []
            for j,regions in bank[p].items():
                predictions.append(np.mean([classify_target(models[r,j],x) for r,x in regions.items()],axis=0))
            errors.append(float(np.max(abs(np.array(predictions)-row["region_scores"]))))
            post,pair = credits(predictions[0])
            fallback.append(post)
            for k,value in (("global",v),("paired_global",paired),("post",post),("pre",credits(predictions[0],1)[0]),
                            ("paired",pair),("shuffle",np.mean([credits(x)[0] for x in predictions[1:]]))):
                values[k].append(value)
        check_report(group,eligible,baseline,fallback,values,result[group])
        tested[group] = len(eligible)
    require(max(errors)<1e-8,"Individual decision scores differ")
    return dict(replayed_people=len(raw),eligible=tested,regions=len(supported),location_shuffles=16,
                max_absolute_score_error=max(errors),original_and_regional_decisions_verified=True,
                aggregate_credits_and_sign_tests_verified=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    print(json.dumps(audit(parser.parse_args().root),sort_keys=True,indent=2))
