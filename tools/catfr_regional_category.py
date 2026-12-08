"""Evaluate anatomical pooling on two fixed visual-word cohorts from catFR1."""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from tools.catfr_first_category import ANNEX, REV
from tools.catfr_region_inventory import regional_labels
from tools.catfr_visible_category import study_blocks
from tools.fr_neural_wave import blob_index
from tools.fr_onset import ci, classify, verified
from tools.fr_order import digest, git, json_bytes
from tools.fr_order_neural import DOCS
from tools.fr_same_word_report import pooled
from tools.fr_visible import comparison, prefix, session_reader, win
from tools.repfr_state import features

NAME = "catfr-regional-category"
SOURCES = ("catfr-visible-category", "catfr-category-ranking-check")
SHUFFLES = 16


def legacy(root, kind):
    suffix = "plan" if kind == "plan" else "features"
    return [verified(root/name/(kind+".json"), DOCS/(name+"-"+suffix+".json"), kind+"_sha256")
            for name in SOURCES]


def make_plan(root):
    primary, extra = legacy(root, "plan")
    if primary["train"] != extra["train"]:
        raise ValueError("Different training questions")
    groups = dict(train=primary["train"], main=primary["test"], check=extra["test"])
    people = [q["person"] for rows in groups.values() for q in rows]
    train_words = {w for q in groups["train"] for w in q["words"]}
    test_words = {w for k in ("main","check") for q in groups[k] for w in q["words"]}
    if len(people) != len(set(people)) or train_words & test_words:
        raise ValueError("Participant or training-word overlap")
    inventory = json.loads((DOCS/"catfr-region-inventory.json").read_bytes())
    if inventory["revision"] != REV or inventory["development_people"] != len(groups["train"]):
        raise ValueError("Inventory provenance differs")
    counts = {r:n for r,n in inventory["people_per_region_at_least_four"].items() if n >= 12}
    plan = dict(groups=groups, regions=sorted(counts))
    seal = dict(plan_sha256=digest(json_bytes(plan)), revision=REV, annex_revision=ANNEX,
                source_plans={name:digest(json_bytes(v)) for name,v in zip(SOURCES,(primary,extra))},
                people={g:len(q) for g,q in groups.items()}, development_coverage=counts)
    return plan, seal


def metadata(repo, tree, stem):
    def rows(key):
        raw = git(repo,"cat-file","blob",tree[key]).decode("utf-8-sig")
        return csv.DictReader(io.StringIO(raw),delimiter="\t")
    e = stem+"_space-MNI152NLin6ASym_electrodes.tsv"
    c = stem+"_acq-bipolar_channels.tsv"
    if e not in tree or c not in tree:
        return {}
    return {name:"/".join(tag) for name,tag in regional_labels(rows(e),rows(c)).items()}


def assign(groups, person, repeat):
    """Keep each region size, channel union, and training roster fixed."""
    if repeat == 0:
        return groups
    names = sorted((name for members in groups.values() for name in members),
                   key=lambda name:digest(json_bytes([NAME,repeat,person,name])))
    start = 0
    result = {}
    for tag in sorted(groups):
        stop = start+len(groups[tag])
        result[tag] = names[start:stop]
        start = stop
    return result


def predict(bank, train, targets, regions):
    # No held category labels are passed in. Estimate a separate model per region and phase.
    fits = {}
    for region in regions:
        labeled = [bank[p][region][:,[1-tool,tool]] for p,tool in train if region in bank[p]]
        fits[region] = np.stack(labeled,axis=1)  # replicate, donor, class, phase, quartile, band
    out = {}
    for p in targets:
        if len(bank[p]) < 2:
            continue
        individual = []
        for region, target in bank[p].items():
            models = fits[region]
            runs = [np.column_stack([classify(m[:,:,phase],x[:,phase]) for phase in (1,0)])
                    for m,x in zip(models,target)]
            individual.append(runs)
        out[p] = np.mean(individual,axis=0)
    return out


def prepare(root, plan, workers):
    primary, extra = legacy(root,"ledger")
    if primary["train"] != extra["train"]:
        raise ValueError("Different training feature ledgers")
    originals = dict(train=primary["train"],main=primary["test"],check=extra["test"])
    repo = root/"catfr-first-category/ds004809"
    cache = root/"catfr-first-category/cache"
    tree = blob_index(repo,REV)
    versions = {k.split("/")[-1]:v for k,v in blob_index(repo,ANNEX).items() if k.endswith(".edf.log.rmet")}
    lex = json.loads(git(repo,"show",REV+":stimuli/semantic_categories/categories_EN.json"))
    jobs = []
    for group,questions in plan["groups"].items():
        old = originals[group]
        if [(q["person"],q["session"]) for q in questions] != [(r["person"],r["session"]) for r in old]:
            raise ValueError("Baseline ledger and plan identities differ")
        jobs.extend((q["person"],q["session"],q["slots"],r) for q,r in zip(questions,old))

    def extract(job):
        p,s,slots,baseline = job
        stem = prefix(p,s,"catFR1")
        epoch,fs,_ = session_reader(repo,tree,versions,cache,p,s,task="catFR1",dataset="ds004809")
        blocks = study_blocks(repo,tree[stem+"_events.tsv"],p,s,lex)
        wave,good = features(epoch,fs,blocks,slots)
        if (baseline["status"] != "usable" or int(good.sum()) != baseline["channels"]
                or not np.allclose(pooled(wave[:,:,good,:]),baseline["features"],rtol=0,atol=1e-8)
                or dict(spec=epoch.source.spec,parts=epoch.source.parts) != baseline["receipt"]):
            raise ValueError("Global features or waveform receipts changed")
        tags = metadata(repo,tree,stem)
        groups = defaultdict(list)
        indices = {}
        for i,name in enumerate(epoch.labels):
            if good[i] and tags.get(name) in plan["regions"]:
                indices[name] = i
                groups[tags[name]].append(name)
        return p,(wave,indices,{r:names for r,names in groups.items() if len(names)>=4})

    with ThreadPoolExecutor(workers) as pool:
        data = dict(pool.map(extract,jobs))
    training = [(q["person"],q["tool"]) for q in plan["groups"]["train"]]
    counts = Counter(region for p,_ in training for region in data[p][2])
    regions = sorted(r for r,n in counts.items() if n>=10)
    bank,coverage = {},{}
    for p,(wave,indices,available) in data.items():
        groups = {r:names for r,names in available.items() if r in regions}
        coverage[p] = {r:len(names) for r,names in groups.items()}
        replicas = defaultdict(list)
        for repeat in range(SHUFFLES+1):
            for r,names in assign(groups,p,repeat).items():
                replicas[r].append(pooled(wave[:,:,[indices[name] for name in names],:]))
        bank[p] = {r:np.stack(runs) for r,runs in replicas.items()}
    targets = [r["person"] for g in ("main","check") for r in originals[g]]
    scores = predict(bank,training,targets,regions)
    ledger = dict(training_support={r:counts[r] for r in regions},groups={})
    for group,rows in originals.items():
        output = []
        for r in rows:
            p = r["person"]
            row = dict(person=p,session=r["session"],region_channels=coverage[p])
            if group != "train":
                row["global_scores"] = np.array(r["scores"])[:,:2].tolist()
                if p in scores:
                    row["region_scores"] = scores[p].tolist()
            output.append(row)
        ledger["groups"][group] = output
    return ledger


def credit(scores, tool, phase, paired=False):
    animal,implement = scores[1-tool,phase],scores[tool,phase]
    return win(implement-animal) if paired else (win(-animal)+win(implement))/2


def evaluate(plan, ledger):
    output = {}
    for group in ("main","check"):
        questions = plan["groups"][group]
        rows = ledger["groups"][group]
        if [(q["person"],q["session"]) for q in questions] != [(r["person"],r["session"]) for r in rows]:
            raise ValueError("Evaluation roster mismatch")
        metrics = defaultdict(list)
        fallback = []
        for q,row in zip(questions,rows):
            tool = q["tool"]
            base = np.asarray(row["global_scores"])
            if base.shape != (2,2) or not np.isfinite(base).all():
                raise ValueError("Invalid global scores")
            global_post = credit(base,tool,0)
            if len(row["region_channels"]) < 2:
                if "region_scores" in row:
                    raise ValueError("Unexpected regional decision")
                fallback.append(global_post)
                continue
            scores = np.asarray(row["region_scores"])
            if scores.shape != (1+SHUFFLES,2,2) or not np.isfinite(scores).all():
                raise ValueError("Invalid regional prediction")
            post = credit(scores[0],tool,0)
            fallback.append(post)
            for name,value in (("post",post),("pre",credit(scores[0],tool,1)),("global",global_post),
                               ("shuffle",np.mean([credit(x,tool,0) for x in scores[1:]])),
                               ("paired",credit(scores[0],tool,0,True)),("paired_global",credit(base,tool,0,True))):
                metrics[name].append(value)
        n = len(metrics["post"])
        result = dict(planned=len(rows),eligible=n,combined_credit=2*sum(fallback),
                      full_global_credit=2*sum(credit(np.array(r["global_scores"]),q["tool"],0) for q,r in zip(questions,rows)),
                      gate=False)
        if n:
            result["methods"] = {k:dict(mean=float(np.mean(v)),credit=sum(v)*(1 if k.startswith("paired") else 2),
                                        interval=ci(v)) for k,v in metrics.items()}
            deltas = {k:np.subtract(metrics["post"],v) for k,v in dict(chance=.5,pre=metrics["pre"],
                      global_pool=metrics["global"],scrambled=metrics["shuffle"]).items()}
            result["contrasts"] = {k:dict(**comparison(d.tolist()),interval=ci(d)) for k,d in deltas.items()}
            result["gate"] = group=="main" and n>=20 and all(
                m["difference"]>0 and m["p"]<=.05 for m in result["contrasts"].values())
        output[group] = result
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage",choices=("plan","prepare","score"))
    parser.add_argument("root",type=Path)
    parser.add_argument("--workers",type=int,default=6)
    a = parser.parse_args()
    folder = a.root/NAME
    folder.mkdir(exist_ok=True)
    if a.stage == "plan":
        data,summary = make_plan(a.root)
        (folder/"plan.json").write_bytes(json_bytes(data))
    else:
        plan = verified(folder/"plan.json",DOCS/(NAME+"-plan.json"),"plan_sha256")
        if a.stage == "prepare":
            data = prepare(a.root,plan,a.workers)
            (folder/"ledger.json").write_bytes(json_bytes(data))
            summary = dict(plan_sha256=digest(json_bytes(plan)),ledger_sha256=digest(json_bytes(data)),
                           training_support=data["training_support"],eligible={
                               k:sum("region_scores" in r for r in data["groups"][k]) for k in ("main","check")})
        else:
            data = verified(folder/"ledger.json",DOCS/(NAME+"-features.json"),"ledger_sha256")
            summary = evaluate(plan,data)
    print(json.dumps(summary,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
