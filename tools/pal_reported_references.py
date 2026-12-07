"""Upper-bound PAL1/PAL2 reference coverage when all annotated spoken words are considered."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from tools import pal_strict as strict


def all_reports(root, targets, leads):
    observed = defaultdict(lambda:defaultdict(set))
    for task in ("PAL1","PAL2"):
        for path in strict.tables(root/"data",task):
            p,s,_ = path.name.removesuffix("_events.tsv").split("_")
            p = p[4:]
            s = int(s[4:]) + (strict.PAL2_OFFSET if task=="PAL2" else 0)
            if p not in targets or (p,s) not in leads:
                continue
            rows = strict.study.single.pal.tsv(path)
            keep = strict.clean_lists(rows) if task=="PAL2" else None
            for n,_,probes,speech in strict.study.single.pal.phase_rows(rows):
                if keep is not None and n not in keep:
                    continue
                cues = defaultdict(set)
                for q in probes:
                    cues[q["probepos"]].add(q["probe_word"])
                for utterance in speech:
                    prompts = cues[utterance["probepos"]]
                    if len(prompts)==1:
                        observed[p][utterance["resp_word"]].add((s,n,next(iter(prompts))))
    return observed


def coverage(root):
    people,leads,_,design = strict.assemble(root)
    if design!=strict.read_result("design"):
        raise ValueError("Registered PAL1/PAL2 inputs changed")
    observed = all_reports(root,design["after"],leads)
    available = {"registered":set(),"all_reports_without_echoes":set(),"including_prompt_echoes":set()}
    for p in design["after"]:
        old = defaultdict(set)
        for row in people[p]:
            old[row.said].add((row.session,row.number,row.cue))
        for a,b in strict.study.alternatives(people[p],leads,p):
            if a.partner!=b.partner or strict.study.contextual_margin(a,b)!=(0,0):
                continue
            omitted = {(a.session,a.number),(b.session,b.number)}
            for mode,found in available.items():
                sources = old if mode=="registered" else observed[p]
                def sessions(word):
                    return {s for s,n,cue in sources[word] if (s,n) not in omitted and cue!=a.cue
                            and (mode=="including_prompt_echoes" or cue!=word)}
                candidates = sessions(a.said) & sessions(b.said)
                if any(set(leads[p,s]).intersection(leads[p,a.session],leads[p,b.session]) for s in candidates):
                    found.add((p,a.cue,a.key,b.key))
    original = available["registered"]
    if not original <= available["all_reports_without_echoes"] <= available["including_prompt_echoes"]:
        raise ValueError("Reference sets are not nested")
    return {mode:dict(combinations=len(found),person_cues=len({(p,cue) for p,cue,_,_ in found}),
                      people=len({p for p,_,_,_ in found}),additional_pairs=sorted(found-original))
            for mode,found in available.items()}


if __name__=="__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("root",type=Path)
    print(json.dumps(coverage(cmd.parse_args().root),sort_keys=True,indent=2))
