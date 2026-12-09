"""Re-score pinned half margins, archive decisions and held-out directions without scientific dependencies."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.codebook_reader import first_map, remap
from engram.paired_packets import MODELS
from engram.probe_reader import IDS, allocation, compact_answers
from tools.codebook_design import CONDITIONS
from tools.episode_score import compare
from tools.offset_rules import ARMS, AUDIT_SEEDS, BATCHES, ZERO, arm_session, load_profile, readings
from tools.probe_design import session_id, unpack
from tools.probe_score import reference
from tools.recode_episode_score import field_origins
from tools.retry_score import load_sealed
from tools.screen_score import skewed_reference


def by_side(codes, labels):
    if len(codes) != len(labels) or Counter(labels) != {"L":256, "R":256}:
        raise ValueError("known-direction roster differs")
    counts = {side:dict(correct=0, wrong=0, conflict=0, missing=0) for side in "LR"}
    for code, label in zip(codes, labels):
        key = {"-":"missing", "x":"conflict", label:"correct", ("R" if label=="L" else "L"):"wrong"}[code]
        counts[label][key] += 1
    return counts


def audit_checks(before, after):
    left, right = (before[c]["correct"] for c in "LR")
    new_l, new_r = (after[c]["correct"] for c in "LR")
    wrong_delta = sum(after[c]["wrong"] - before[c]["wrong"] for c in "LR")
    return dict(gap_smaller=abs(new_l-new_r)<abs(left-right), gap_within_5pp=100*abs(new_l-new_r)<=5*256,
                weaker_side_preserved=min(new_l,new_r)>=min(left,right),
                correct_preserved=100*(left+right-new_l-new_r)<=2*512, wrong_bounded=100*wrong_delta<=512)


def episode_checks(totals):
    checks = {}
    gain = wrong = 0
    for cond,(channel,_) in CONDITIONS.items():
        a, b = (totals[cond][k]["old_to_new"]["episodes"] for k in ("A0","A1"))
        delta = b["exact"] - a["exact"]
        checks[cond + "/exact_preserved"] = delta >= 0
        if channel == "baseline":
            gain += delta
            wrong += b["complete_wrong"] - a["complete_wrong"]
    checks.update(normal_gain=gain >= 32, normal_complete_wrong_bounded=wrong <= 0)
    return checks


def check_pin(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}",value):
        raise ValueError("invalid digest")


def verify(row, seed, cond, thresholds, pin):
    if row["profile_sha256"] != pin:
        raise ValueError("wrong fitted profile")
    mask = first_map(str(seed))
    for m in ("A","M"):
        e = row["evidence"][m]
        ids = e["retest_ids"]
        if len(e["first_scores"]) != len(IDS) or len(ids) != len(e["retest_scores"]):
            raise ValueError("invalid margin roster")
        check_pin(e["first_wave_sha256"])
        check_pin(e["retest_wave_sha256"])
        union = set()
        for adjusted, cut in enumerate((ZERO, thresholds)):
            arm = m + str(adjusted)
            rec = row[arm]
            version = "paired-offset-v1-" + pin[:16] if adjusted else MODELS["agreement"]
            if rec["id"] != arm_session(seed, cond, arm, pin)+"-"+m or rec["model_version"] != version:
                raise ValueError("cold model or session mismatch")
            for key in ("first_sha","second_sha"):
                check_pin(rec[key])
            first = readings(e["first_scores"], cut)
            selected = allocation(first, str(seed), "A", None)[2]
            if rec["first"] != first or rec["retests"] != selected:
                raise ValueError("first cold reads or allocation disagree with margins")
            second_by_id = dict(zip(ids, readings(e["retest_scores"], cut)))
            if not set(selected) <= second_by_id.keys():
                raise ValueError("missing matched physical retest")
            second = "".join(second_by_id[i] for i in selected)
            if rec["second"] != second or len(first)+len(selected)!=256:
                raise ValueError("cold retest readings or budget disagree")
            union.update(selected)
            if m == "M":
                first = remap(first, range(len(IDS)), mask)
                second = remap(second, selected, mask)
            if rec["answers"] != compact_answers(first, selected, second, False):
                raise ValueError("cold episode answer disagrees with calibration or codebook")
        if ids != sorted(union):
            raise ValueError("retest roster differs from union of both allocations")
    a, m = (row["evidence"][k] for k in ("A","M"))
    for i in range(len(IDS)):
        if not mask[i] and a["first_scores"][i] != m["first_scores"][i]:
            raise ValueError("unchanged physical signal has different margins")


def score(batch, rows, refs, thresholds, pin):
    seeds = BATCHES[batch]
    if (set(rows) != {"known"} | {session_id(s,c) for s in seeds for c in CONDITIONS}
            or set(refs) != {"known"} | set(map(str,seeds))):
        raise ValueError("unexpected session or reference roster")
    audit = rows["known"]
    if (audit["profile_sha256"] != pin or audit["seed"] != AUDIT_SEEDS[batch] or len(audit["wave_sha256"]) != 8
            or audit["zero"] != readings(audit["scores"], ZERO) or audit["adjusted"] != readings(audit["scores"], thresholds)):
        raise ValueError("held-out margins or prediction record inconsistent")
    for h in audit["wave_sha256"]:
        check_pin(h)
    known = {k:by_side(audit[k], refs["known"]) for k in ("zero", "adjusted")}
    ac = audit_checks(known["zero"], known["adjusted"])
    for seed in seeds:
        ref = refs[str(seed)]
        if set(ref) != {"balanced","left","right"}:
            raise ValueError("wrong content roster")
        for k in ("world","old"):
            if [s.translate(str.maketrans("CBLR","BCRL")) for s in ref["left"][k]] != ref["right"][k]:
                raise ValueError("skewed references not mirrored")
    totals, sessions = {}, {}
    for cond,(_,profile) in CONDITIONS.items():
        answers = {arm:[] for arm in ARMS}
        worlds, olds = [], []
        for seed in seeds:
            sid = session_id(seed,cond)
            row = rows[sid]
            verify(row,seed,cond,thresholds,pin)
            ref = refs[str(seed)][profile]
            world,old = reference(ref) if profile=="balanced" else skewed_reference(ref,profile)
            worlds.extend(world)
            olds.extend(old)
            per_arm = {}
            for arm in ARMS:
                observed = list(map(unpack,row[arm]["answers"]))
                per_arm[arm] = compare(old,observed)["episodes"]
                answers[arm].extend(observed)
            sessions[sid] = dict(seed=seed, condition=cond, episodes=per_arm)
        totals[cond] = {k:dict(old_to_new=compare(olds,v),world_to_new=compare(worlds,v),
                               field_origins=field_origins(worlds,olds,v)) for k,v in answers.items()}
    ec = episode_checks(totals)
    return dict(known=known, direction_checks=ac, episode_checks=ec, passed=all(ac.values()) and all(ec.values()),
                totals=totals, by_session=sessions, audit_sends=512, episode_sends_per_arm_per_condition=len(seeds)*256)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory","receipts","profile","fit_receipt","output"):
        cli.add_argument(arg,type=Path)
    args = cli.parse_args()
    thresholds,pin = load_profile(args.profile,args.fit_receipt)
    batches = {b:score(b,*load_sealed(args.directory/b,args.receipts/b/"receipt.json"),thresholds,pin) for b in BATCHES}
    result = dict(fit_sends=512, thresholds=thresholds, profile_sha256=pin, batches=batches,
                  advance=all(b["passed"] for b in batches.values()))
    atomic_write(args.output,(json.dumps(result,indent=2)+"\n").encode())
