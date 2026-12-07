"""Does prespeech EEG improve five-way identification beyond the frozen timing model?"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import brentq
from scipy.special import softmax

from tools import pal_confirm as confirm
from tools import pal_dyad as dyad
from tools import pal_expanded as expanded
from tools import pal_report as pal

MODEL = pal.DOCS / "pal-increment-model.json"
RIDGE = .01


def candidates(clock, neural, cue, said):
    """Drop the prompted pair before normalizing evidence or finding the target."""
    ids = np.delete(np.arange(6), cue)
    if said not in ids:
        raise ValueError("Expected a noncue report")
    return np.log(clock[ids]), dyad.standardized(neural[ids]), int(np.flatnonzero(ids == said)[0])


def timing():
    return np.asarray(json.loads(expanded.MODEL.read_text())["clocks"]["error"])


def fit_weight(groups):
    """Minimize equal-person multinomial log loss plus a fixed quadratic penalty."""
    if not groups or any(not rows for rows in groups):
        raise ValueError("Each calibration participant must supply a noncue report")
    weights = np.concatenate([np.full(len(rows), 1/(len(groups)*len(rows))) for rows in groups])
    base, signal, y = zip(*(case for rows in groups for case in rows))
    base, signal = np.asarray(base), np.asarray(signal)
    target = signal[np.arange(len(y)), y]
    def gradient(beta):
        probs = softmax(base + beta*signal, axis=1)
        return np.dot(weights, (probs * signal).sum(axis=1) - target) + RIDGE*beta
    if gradient(0.) >= 0:
        return 0.
    # Standardized five-candidate values have magnitude at most two.
    return float(brentq(gradient, 0., 5./RIDGE, xtol=1e-12))


def calibrate(first_data, first_banks, second_data, second_banks):
    held = set(dyad.people(dyad.SOURCES))
    clock = timing()
    groups = []
    counts = {}
    cohorts = ((first_data, first_banks, expanded, expanded.NEW, False),
               (second_data, second_banks, confirm, confirm.PEOPLE, True))
    for cache, banks, module, people, require_recording in cohorts:
        support = json.loads(module.SUPPORT.read_text())
        ledger = json.loads(module.LEDGER.read_text())
        use = [p for p in people if p not in held and support[p]["errors"]]
        truth, actual = expanded.enrollment(cache, use, module.SOURCES, require_recording=require_recording)
        for p in use:
            if actual[p] != support[p]:
                raise ValueError(f"Calibration labels changed for {p}")
            archive = expanded.read_archive(banks, p, ledger[p])
            bins = expanded.response_bins(cache, p, module.SOURCES)
            cases = []
            for n,j,c,y in truth[p]:
                if c != y:
                    i = archive["index"][n]
                    if not archive["valid"][i,j]:
                        raise ValueError(f"Missing speech anchor for {p}")
                    cases.append(candidates(clock[bins[n][j],j], archive["scores"]["voice"][i,j], c, y))
            counts[p] = len(cases)
            groups.append(cases)
    return dict(beta=fit_weight(groups), ridge=RIDGE, training_counts=counts,
                clock_model_sha256=pal.common.fingerprint(expanded.MODEL))


def evaluate(cache, banks):
    model = json.loads(MODEL.read_text())
    records, design = dyad.enroll(cache)
    if model["clock_model_sha256"] != pal.common.fingerprint(expanded.MODEL):
        raise ValueError("Base timing model changed")
    if set(model["training_counts"]) & set(records):
        raise ValueError("EEG calibration overlaps with evaluation participants")
    if dyad.digest(design) != dyad.digest(json.loads(dyad.DESIGN.read_text())):
        raise ValueError("Evaluation cohort or labels changed")
    ledger = json.loads(dyad.BANKS.read_text())
    clock = timing()
    detail = {}
    transitions = dict(improved=0, worsened=0, unchanged=0)
    for p, rows in records.items():
        archive = expanded.read_archive(banks, p, ledger[p], session=1)
        scores = archive["scores"]["voice"]
        if pal.decision_digest(scores) != ledger[p]["voice_decisions"]:
            raise ValueError(f"Prespeech ordering changed for {p}")
        counts = dict(n=0, clock=0., voice=0., combined=0.)
        for t in rows:
            if t.cue == t.said:
                continue
            i = archive["index"][t.number]
            if not archive["valid"][i,t.query]:
                raise ValueError(f"Missing speech anchor for {p}")
            base, signal, y = candidates(clock[t.bin,t.query], scores[i,t.query], t.cue, t.said)
            before = pal.first_credit(base, y)
            after = pal.first_credit(base + model["beta"]*signal, y)
            counts["n"] += 1
            counts["clock"] += before
            counts["voice"] += pal.first_credit(signal, y)
            counts["combined"] += after
            delta = after - before
            transitions["improved" if delta > 0 else "worsened" if delta < 0 else "unchanged"] += 1
        detail[p] = counts
    use = [s for s in detail.values() if s["n"]]
    methods = ("clock", "voice", "combined")
    hits = {m:sum(s[m] for s in use) for m in methods}
    equal = {m:float(np.mean([s[m]/s["n"] for s in use])) for m in methods}
    differences = [(s["combined"]-s["clock"])/s["n"] for s in use]
    reference = confirm.exact(differences)
    return dict(n=sum(s["n"] for s in use), hits=hits, equal_person=equal, transitions=transitions,
                participants=detail, paired_reference=reference,
                improvement=bool(hits["combined"]>hits["clock"] and equal["combined"]>equal["clock"]
                                 and reference["p"]<=.05))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    verbs = parser.add_subparsers(dest="verb",required=True)
    fit = verbs.add_parser("fit", help="Use two first-session cohorts, excluding evaluation identities")
    for arg in ("expanded_data","expanded_banks","confirm_data","confirm_banks"):
        fit.add_argument(arg,type=Path)
    score = verbs.add_parser("score")
    score.add_argument("dyad_data",type=Path)
    score.add_argument("dyad_banks",type=Path)
    args = parser.parse_args()
    if args.verb == "fit":
        result = calibrate(args.expanded_data,args.expanded_banks,args.confirm_data,args.confirm_banks)
    else:
        result = evaluate(args.dyad_data,args.dyad_banks)
    print(json.dumps(result,sort_keys=True,indent=2))
