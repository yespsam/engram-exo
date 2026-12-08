"""Inventory within-person, held-vocabulary first recalls in the PEERS ltpFR2 data."""
import argparse
import csv
import io
import json
import re
import subprocess
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

from tools.catfr_first_category import ANIMAL, REV as CAT_REV, TOOL
from tools.fr_neural_wave import blob_index
from tools.fr_order import digest, git, json_bytes

REV = "798377a4d33134c86a239f7424531c2e8570cf61"
POOL = "stimuli/wordpools/wasnorm_wordpool_576.txt"
EVENTS = re.compile(r"sub-(LTP\d+)/ses-(\d+)/eeg/sub-\1_ses-\2_task-ltpFR2_events.tsv")
LEVELS = ("same_session_layout", "same_session_counts_position", "any_session_counts_position", "any_opposite")
DOSES = (0,1,2,4)


@contextmanager
def blobs(repo):
    with subprocess.Popen(["git","-C",str(repo),"cat-file","--batch"],stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        def get(oid):
            proc.stdin.write(oid.encode()+b"\n")
            proc.stdin.flush()
            header = proc.stdout.readline().split()
            if len(header)!=3 or header[:2]!=[oid.encode(),b"blob"]:
                raise ValueError("Missing metadata blob "+oid)
            size = int(header[2])
            data = proc.stdout.read(size)
            if len(data)!=size or proc.stdout.read(1)!=b"\n":
                raise ValueError("Incomplete Git blob")
            return data
        try:
            yield get
        finally:
            proc.stdin.close()


def read_visit(raw,person,session,meta,pool,tags,*,all_words=False):
    fs = float(meta["SamplingFrequency"])
    duration = float(meta["RecordingDuration"])
    if meta["TaskName"]!="ltpFR2" or fs<=0 or duration<=0:
        raise ValueError("Invalid EEG sidecar")
    lists = defaultdict(list)
    for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")),delimiter="\t"):
        if r["trial"] in ("n/a","") or int(r["trial"])<=0:
            continue
        if (r["subject"],r["experiment"],r["session"])!=(person,"ltpFR2",str(session)):
            return "unverified_event_identity",[]
        lists[int(r["trial"])].append(r)
    if not any(r["trial_type"]=="WORD" for rs in lists.values() for r in rs):
        return "no_study_words",[]
    if any(r["stim_file"]!=POOL.removeprefix("stimuli/") or r["item_name"] not in pool
           for rs in lists.values() for r in rs if r["trial_type"]=="WORD"):
        return "nonstandard_word_pool",[]
    events = []
    for number,rows in lists.items():
        study = sorted((r for r in rows if r["trial_type"]=="WORD"),key=lambda r:float(r["onset"]))
        words = [r["item_name"] for r in study]
        starts = [r for r in rows if r["trial_type"]=="REC_START"]
        oral = sorted((r for r in rows if r["trial_type"].startswith("REC_WORD")),key=lambda r:float(r["onset"]))
        if len(words)!=24 or len(set(words))!=24 or len(starts)!=1 or not oral:
            continue
        first = oral[0]
        word = first["item_name"]
        if first["trial_type"]!="REC_WORD" or word not in words or (not all_words and word not in tags):
            continue
        if len(oral)>1 and float(oral[1]["onset"])==float(first["onset"]):
            continue
        pos = words.index(word)
        if (first["item_num"]!=study[pos]["item_num"] or int(first["item_num"])<=0 or
                first["stim_file"]!=study[pos]["stim_file"]):
            continue
        clocks = [(float(r["onset"]),int(r["sample"])) for r in [*study,starts[0],first]]
        if (any(not 0<=t<=duration+.002 or j<0 or abs(t-j/fs)>.01 for t,j in clocks)
                or any(t1<=t0 or j1<=j0 for (t0,j0),(t1,j1) in zip(clocks,clocks[1:]))):
            continue
        lag_ms = round(1000*(clocks[-1][0]-clocks[-2][0]))
        if lag_ms<1500 or lag_ms>75000:
            continue
        layout = "".join(tags.get(w,"X") for w in words)
        if not all_words and ("A" not in layout or "T" not in layout):
            continue
        events.append(dict(session=session,list=number,word=word,tag=tags.get(word,"X"),position=pos,layout=layout,
                           words=words,lag_ms=lag_ms,sample=clocks[-1][1],fs=fs))
    return "standard",events


def levels(a,b):
    out = ["any_opposite"]
    if abs(a["lag_ms"]-b["lag_ms"])>1000:
        return out
    same = a["session"]==b["session"]
    if same and a["layout"]==b["layout"]:
        out.append("same_session_layout")
    if (a["position"]//6==b["position"]//6
            and all(a["layout"].count(t)==b["layout"].count(t) for t in ("A","T"))):
        out.append("any_session_counts_position")
        if same:
            out.append("same_session_counts_position")
    return out


def key(q):
    return [q["session"],q["list"]]


def select(person,visits):
    ordered = sorted(visits)
    cut = len(ordered)//2
    train = [q for s in ordered[:cut] for q in visits[s]]
    held = [q for s in ordered[cut:] for q in visits[s]]
    maxima = dict.fromkeys(LEVELS,-1)
    selected,by_words = {},{}
    for a in (q for q in held if q["tag"]=="A"):
        for b in (q for q in held if q["tag"]=="T"):
            words = (a["word"],b["word"])
            if words not in by_words:
                eligible = [q for q in train if set(words).isdisjoint(q["words"])]
                by_words[words] = (min(len({q["word"] for q in eligible if q["tag"]==t}) for t in ("A","T")),eligible)
            dose,eligible = by_words[words]
            h = digest(json_bytes(["peers-personal-v1",person,key(a),key(b)]))
            for level in levels(a,b):
                maxima[level] = max(maxima[level],dose)
                if dose>=2 and (level not in selected or h<selected[level][0]):
                    selected[level] = (h,dict(person=person,targets=[a,b],training=eligible))
    return maxima,{k:v for k,(_,v) in selected.items()}


def recordings(repo,tree,pool,tags,*,all_words=False):
    rosters,formats = defaultdict(dict),Counter()
    screened,standard_formats,raw_paths = set(),Counter(),{}
    visit_status = Counter()
    with blobs(repo) as read:
        for path,oid in tree.items():
            match = EVENTS.fullmatch(path)
            if not match:
                continue
            person,session = match[1],int(match[2])
            stem = path.removesuffix("_events.tsv")
            files = [ext for ext in ("edf","bdf") if stem+"_eeg."+ext in tree]
            if len(files)!=1 or not all(stem+suffix in tree for suffix in ("_eeg.json","_channels.tsv")):
                continue
            ext = files[0]
            formats[ext]+=1
            screened.add(person)
            status,events = read_visit(read(oid),person,session,json.loads(read(tree[stem+"_eeg.json"])),pool,tags,all_words=all_words)
            visit_status[status]+=1
            if status=="standard":
                standard_formats[ext]+=1
                rosters[person][session] = events
                raw_paths[person,session] = stem+"_eeg."+ext
    coverage = dict(screened_people=len(screened),visit_status=dict(visit_status),raw_files=dict(formats),
                    standard_pool_raw_files=dict(standard_formats),standard_people=len(rosters),
                    people_with_multiple_standard_sessions=sum(len(v)>=2 for v in rosters.values()))
    return rosters,raw_paths,coverage


def read_pool(repo,tree,pool_path):
    data = pool_path.read_bytes()
    annex = Path(git(repo,"cat-file","blob",tree[POOL]).decode()).name
    if annex!=f"SHA256E-s{len(data)}--{digest(data)}.txt":
        raise ValueError("Word pool differs from pinned annex object")
    pool = set(data.decode("utf-8-sig").upper().split())
    if len(pool)!=576:
        raise ValueError("Unexpected pool size")
    return pool,digest(data)


def inventory(repo,cat,pool_path):
    tree = blob_index(repo,REV)
    pool,pool_hash = read_pool(repo,tree,pool_path)
    lex = json.loads(git(cat,"show",CAT_REV+":stimuli/semantic_categories/categories_EN.json"))
    tags = {}
    for label,cats in (("A",ANIMAL),("T",TOOL)):
        for category in cats:
            for word in pool.intersection(lex[category]):
                if word in tags:
                    raise ValueError("Ambiguous category")
                tags[word] = label
    rosters,raw_paths,coverage = recordings(repo,tree,pool,tags)
    counts = {k:Counter({d:0 for d in DOSES}) for k in LEVELS}
    selected = {k:[] for k in LEVELS}
    for person,visits in sorted(rosters.items()):
        maxdose,plans = select(person,visits)
        for k,n in maxdose.items():
            for d in DOSES:
                counts[k][d]+=n>=d
        for k,row in plans.items():
            for q in row["targets"]+row["training"]:
                q["path"] = raw_paths[person,q["session"]]
            selected[k].append(row)
    summaries = {}
    for k,rows in selected.items():
        words = [{r["targets"][i]["word"] for r in rows} for i in (0,1)]
        summaries[k] = dict(people=len(rows),test_responses=2*len(rows),distinct_animal_words=len(words[0]),
                            distinct_tool_words=len(words[1]))
    return selected,dict(dataset_revision=REV,category_revision=CAT_REV,word_pool_sha256=pool_hash,
                         category_vocabulary=dict(Counter(tags.values())),**coverage,
                         qualifying_first_responses=sum(len(q) for v in rosters.values() for q in v.values()),
                         people_by_early_words_per_class=counts,selected_at_two_per_class=summaries,
                         selected_sha256=digest(json_bytes(selected)),eligible_for_primary_predictions=counts[LEVELS[0]][2]>=20)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("repo","catfr","pool","private_plan"):
        parser.add_argument(arg,type=Path)
    args = parser.parse_args()
    plan,summary = inventory(args.repo,args.catfr,args.pool)
    args.private_plan.write_bytes(json_bytes(plan))
    print(json.dumps(summary,sort_keys=True,indent=2))
