"""Count same-session FR1 verbal references for the registered strict PAL pairs."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from tools import pal_strict as study

FR1 = "d11145061fdd9b8996ce0ccd5ef30690bca560f6"


def coverage(root, directory):
    people,channels,plan,design = study.assemble(root)
    if design != study.read_result("design"):
        raise ValueError("Strict enrollment differs")
    eligible = set(design["after"])
    rosters = defaultdict(list)
    hashes = {}
    for path in sorted(directory.rglob("*_task-FR1_events.tsv")):
        p = path.name.split("_")[0][4:]
        if p not in eligible:
            continue
        if path.name in hashes:
            raise ValueError("Duplicate FR1 event table")
        hashes[path.name] = study.study.single.pal.common.fingerprint(path)
        rosters[p].append({r["item_name"] for r in study.study.single.pal.tsv(path)
                           if r["trial_type"]=="REC_WORD" and int(r["list"])>0})
    counts, cues = Counter(),set()
    for p,rows in people.items():
        for a,b in study.study.alternatives(rows,channels,p):
            if (a.partner==b.partner and study.study.contextual_margin(a,b)==(0,0)
                    and any({a.said,b.said} <= words for words in rosters.get(p,[]))):
                counts[p] += 1
                cues.add((p,a.cue))
    old = {e["p"] for e in plan["combined"]}
    return dict(fr1_revision=FR1,table_hashes=hashes,people_with_tables=sorted(rosters),
                matching_raw_pairs=dict(counts),distinct_person_cues=len(cues),new_people=sorted(set(counts)-old))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("fr1_events",type=Path)
    args = parser.parse_args()
    print(json.dumps(coverage(args.root,args.fr1_events),sort_keys=True,indent=2))
