"""Confirm a switch rule for the six-way first choice in the remaining PAL1 cohort."""
import argparse
from collections import Counter
import json

import numpy as np

from tools import pal_expanded as expanded
from tools import pal_report as pal

PEOPLE = ("R1131M", "R1136N", "R1141T", "R1142N", "R1149N", "R1162N", "R1175N",
          "R1185N", "R1196N", "R1202M", "R1212P", "R1215M", "R1223E", "R1228M",
          "R1229M", "R1232N", "R1238N", "R1250N", "R1263C", "R1276D", "R1278E",
          "R1283T", "R1284N", "R1297T", "R1303E", "R1312N", "R1318N", "R1333N",
          "R1353N", "R1392N")
SOURCES = pal.SOURCES.with_name("pal-confirm-sources.json")
SUPPORT = pal.DOCS / "pal-confirm-support.json"
RULE = pal.DOCS / "pal-confirm-rule.json"
LEDGER = pal.DOCS / "pal-confirm-banks.json"
THRESHOLDS = (-1., -.5, 0., .5, 1., 1.5, 2., None)


def protected(scores, threshold):
    """Start with fused ranks; keep the baseline first choice unless the switch qualifies."""
    base, blend, voice = (scores[m] for m in ("baseline", "blend", "voice"))
    def top_two(x):
        ordered = np.sort(x, axis=-1)
        gap = ordered[..., -1] - ordered[..., -2]
        standardized = gap / np.maximum(x.std(axis=-1), 1e-8)
        return x.argmax(axis=-1), gap > 1e-12, standardized
    old, old_unique, old_margin = top_two(base)
    new, new_unique, new_margin = top_two(blend)
    third, third_unique, _ = top_two(voice)
    switch = ((new == third) & third_unique & new_unique &
              (new_margin - old_margin >= (np.inf if threshold is None else threshold)))
    result = blend.copy()
    preserve = (old != new) & ~switch
    where = np.nonzero(preserve)
    result[(*where, old[where])] = blend.max(axis=-1)[where]+1.
    # Preserve deterministic tie credit in the baseline or blended first position.
    tied = ~old_unique | ~new_unique
    result[tied] = base[tied]
    return result


def calibration(cache, directory, model):
    truth, _ = expanded.enrollment(cache, expanded.NEW)
    ledger = json.loads(expanded.LEDGER.read_text())
    outcomes = [[] for _ in THRESHOLDS]
    control = []
    for p, rows in truth.items():
        a = expanded.read_archive(directory, p, ledger[p])
        scores = expanded.predictions(a, np.array(model["weights"]))
        control.append(expanded.counts(a, rows, scores["baseline"]))
        for i, threshold in enumerate(THRESHOLDS):
            outcomes[i].append(expanded.counts(a, rows, protected(scores, threshold)))
    base = expanded.summarize(control)
    candidates = [expanded.summarize(group) for group in outcomes]
    qualified = [i for i,r in enumerate(candidates) if r["six_first"] >= base["six_first"]]
    best = max(qualified, key=lambda i: (candidates[i]["correct"], candidates[i]["six_first"], i))
    return dict(threshold=THRESHOLDS[best], thresholds=list(THRESHOLDS), candidates=candidates, baseline=base)


def exact(differences):
    """Exact sign count via two sorted half-sums, without allocating an array of size 2**n."""
    def half(seq):
        sums = np.array([0.])
        for value in seq:
            sums = np.concatenate((sums+value, sums-value))
        return sums
    mid = len(differences)//2
    left = half(differences[:mid])
    right = np.sort(half(differences[mid:]))
    target = sum(differences)-1e-12
    count = int(np.sum(len(right)-np.searchsorted(right, target-left, side="left")))
    n = len(left)*len(right)
    return dict(at_least=count, permutations=n, p=count/n)


def outcomes(directory, p, model, rule, entry=None):
    a = expanded.read_archive(directory, p, entry)
    scores = expanded.predictions(a, np.array(model["weights"]))
    return a, {"baseline":scores["baseline"], "blend":scores["blend"], "protected":protected(scores,rule["threshold"])}


def run(cache, directory, commit=False):
    support = json.loads(SUPPORT.read_text())
    model = json.loads(expanded.MODEL.read_text())
    rule = json.loads(RULE.read_text())
    ledger = {} if commit else json.loads(LEDGER.read_text())
    if not commit:
        truth, actual = expanded.enrollment(cache, PEOPLE, SOURCES, require_recording=True)
        if actual != support:
            raise ValueError("Behavioral commitment differs")
    per_person = {}
    changes = Counter(pair_gained=0, pair_lost=0, pair_unchanged=0, first_gained=0, first_lost=0, first_unchanged=0)
    for p in PEOPLE:
        if not support[p]["reported"]:
            continue
        a, scores = outcomes(directory, p, model, rule, None if commit else ledger[p])
        digests = {method+"_decisions":pal.decision_digest(s) for method,s in scores.items()}
        if commit:
            ledger[p] = {m:pal.common.fingerprint(directory/f"{p}-{m}.nor") for m in expanded.MODES}
            ledger[p].update(digests)
            continue
        if any(ledger[p][k]!=v for k,v in digests.items()):
            raise ValueError("Held-out candidate rankings changed")
        rows = truth[p]
        per_person[p] = {m:expanded.counts(a, rows, s) for m,s in scores.items()}
        per_person[p]["clock"] = expanded.clock_performance(cache, p, rows, model["clocks"], SOURCES)
        for number,j,c,y in rows:
            i = a["index"][number]
            old, new = [scores[m][i,j] for m in ("baseline","protected")]
            delta = pal.first_credit(new,y)-pal.first_credit(old,y)
            changes["first_gained" if delta>0 else "first_lost" if delta<0 else "first_unchanged"] += 1
            if c!=y:
                delta = float(pal.credits(new[y]-new[c]))-float(pal.credits(old[y]-old[c]))
                changes["pair_gained" if delta>0 else "pair_lost" if delta<0 else "pair_unchanged"] += 1
    if commit:
        return ledger
    methods = {m:expanded.summarize([s[m] for s in per_person.values()]) for m in ("baseline","blend","protected","clock")}
    used = [s for s in per_person.values() if s["protected"]["errors"]]
    refs = {}
    for m in ("baseline", "clock", "chance"):
        diffs = [(s["protected"]["correct"]-(s[m]["correct"] if m!="chance" else .5*s["protected"]["errors"]))
                 /s["protected"]["errors"] for s in used]
        refs[m] = exact(diffs)
    final, old = methods["protected"], methods["baseline"]
    passed = (len(used)>=10 and final["errors"]>=65 and final["correct"]>old["correct"]
              and final["equal_person"]>max(.5,old["equal_person"],methods["clock"]["equal_person"])
              and final["six_first"]>=old["six_first"] and all(r["p"]<=.05 for r in refs.values()))
    return dict(methods=methods, participants=per_person, participants_with_errors=len(used),
                changes=dict(changes), references=refs, passed=bool(passed))


def main():
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb", required=True)
    for name in ("fetch", "enroll", "calibrate", "seal", "commit", "score"):
        sub = verbs.add_parser(name)
        if name != "commit":
            sub.add_argument("cache", type=Path)
        if name not in ("fetch", "enroll"):
            sub.add_argument("directory", type=Path)
        if name == "seal":
            sub.add_argument("person", choices=PEOPLE)
    args = parser.parse_args()
    if args.verb=="fetch":
        pal.common.fetch(args.cache,SOURCES)
        return
    if args.verb=="enroll":
        result=expanded.enrollment(args.cache,PEOPLE,SOURCES, require_recording=True)[1]
    elif args.verb=="calibrate":
        result=calibration(args.cache,args.directory,json.loads(expanded.MODEL.read_text()))
    elif args.verb=="seal":
        result=expanded.seal_one(args.cache,args.directory,args.person,SOURCES, require_recording=True)
    elif args.verb=="commit":
        result=run(None,args.directory,commit=True)
    else:
        result=run(args.cache,args.directory)
    print(json.dumps(result,sort_keys=True,indent=2))


if __name__=="__main__":
    main()
