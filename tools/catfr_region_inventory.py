"""Count regional bipolar-channel coverage in the original visual development cohort."""
import argparse
import csv
import io
import json
from collections import Counter
from pathlib import Path

from tools.catfr_first_category import REV
from tools.catfr_personal_calibration import previous_plan,repo_path
from tools.fr_neural_wave import blob_index
from tools.fr_order import git
from tools.fr_visible import prefix


def regional_labels(contacts,channels):
    lookup={r["name"]:r for r in contacts}
    labels={}
    for ch in channels:
        if (ch["reference"].lower()!="bipolar" or ch["type"] not in ("ECOG","SEEG")
                or ch.get("status","").lower()=="bad"):
            continue
        name=ch["name"]
        ends=[(lookup[name[:k]],lookup[name[k+1:]]) for k,c in enumerate(name)
              if c=="-" and name[:k] in lookup and name[k+1:] in lookup]
        if len(ends)!=1:
            continue
        tags=[(r.get("hemisphere","").strip().upper(),r.get("ind.region","").strip().lower()) for r in ends[0]]
        h,region=tags[0]
        if tags[0]==tags[1] and h in ("L","R") and region not in ("","n/a","nan","none","unknown","-999"):
            labels[name]=(h,region)
    return labels


def regional_counts(contacts,channels):
    return Counter(regional_labels(contacts,channels).values())


def inventory(root):
    rows=previous_plan(root,"catfr-visible-category","catfr-visible-category")["train"]
    repo=repo_path(root,"catFR1")
    tree=blob_index(repo,REV)
    coverage=Counter()
    with_tables=with_two=0
    def records(path):
        return list(csv.DictReader(io.StringIO(git(repo,"cat-file","blob",tree[path]).decode("utf-8-sig")),delimiter="\t"))
    for q in rows:
        stem=prefix(q["person"],q["session"],"catFR1")
        electrodes=stem+"_space-MNI152NLin6ASym_electrodes.tsv"
        channels=stem+"_acq-bipolar_channels.tsv"
        if electrodes not in tree or channels not in tree:
            continue
        with_tables+=1
        counts=regional_counts(records(electrodes),records(channels))
        regions=[region for region,n in counts.items() if n>=4]
        with_two+=len(regions)>=2
        coverage.update(regions)
    return dict(revision=REV,development_people=len(rows),with_tables=with_tables,
                people_with_two_regions_of_four_channels=with_two,
                people_per_region_at_least_four={h+"/"+r:n for (h,r),n in sorted(coverage.items())})


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    print(json.dumps(inventory(parser.parse_args().root),sort_keys=True,indent=2))
