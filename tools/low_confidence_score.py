"""Verify paired cold decisions, then score complete-correct and complete-wrong transitions."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.low_confidence_reader import PROFILE_SHA, choose, flag_bytes
from engram.probe_reader import STATUS, compact_answers
from tools.codebook_design import CONDITIONS
from tools.confidence_rules import grade, load_profile
from tools.low_confidence_design import BATCHES
from tools.probe_design import session_id
from tools.probe_score import reference, verify_arm
from tools.retry_score import load_sealed
from tools.screen_score import skewed_reference
from tools.single_gap_score import transitions

CATEGORIES = ("exact", "complete_wrong", "incomplete")


def summarize(changes):
    before = {a: sum(changes[f"{a}_to_{b}"] for b in CATEGORIES) for a in CATEGORIES}
    after = {b: sum(changes[f"{a}_to_{b}"] for a in CATEGORIES) for b in CATEGORIES}
    avoided = before["complete_wrong"] - changes["complete_wrong_to_complete_wrong"]
    introduced = after["complete_wrong"] - changes["complete_wrong_to_complete_wrong"]
    lost = before["exact"] - changes["exact_to_exact"]
    gained = after["exact"] - changes["exact_to_exact"]
    return dict(A=before, B8=after, avoided=avoided, introduced=introduced, net_avoided=avoided-introduced,
                lost=lost, gained=gained, net_lost=lost-gained, transitions=dict(changes))


def channel_pass(report):
    return report["net_avoided"] > 0 and report["net_lost"] <= 0


def verify(row, session, seed, limits):
    a, b, dispatch = row["A"], row["B8"], row["dispatch"]
    first, flags = grade(dispatch["scores"], limits)
    if (first != a["first"] or first != b["first"] or flags != dispatch["flags"]
            or a["first_sha"] != b["first_sha"] or a["first_sha"] != dispatch["first_sha"]):
        raise ValueError("first archive, margins or flags differ")
    if a["id"] != session + "-A" or verify_arm(a, "A", seed) != 256:
        raise ValueError("wrong A session or budget")
    flag_sha = sha256(flag_bytes(a["first_sha"], flags)).hexdigest()
    if b["id"] != session + "-B8" or flag_sha != b["flag_sha"] or flag_sha != dispatch["flag_sha"]:
        raise ValueError("wrong B8 session or flag binding")
    reserved, selected = choose([STATUS[c] for c in first], flags, str(seed))
    if (b["reserved"] != reserved or b["retests"] != selected or len(first) + len(selected) != 256
            or dispatch["choices"] != {"A": a["retests"], "B8": selected}
            or b["answers"] != compact_answers(first, selected, b["second"], False)):
        raise ValueError("wrong B8 allocation, budget or cold answer")
    if not all(re.fullmatch("[a-f0-9]{64}", d) for d in (b["second_sha"], dispatch["first_wave_sha"], row["retest"]["wave_sha"])):
        raise ValueError("invalid archive or wave digest")
    original, candidate = (dict(zip(r["retests"], r["second"])) for r in (a, b))
    shared = original.keys() & candidate.keys()
    if (row["retest"]["ids"] != sorted(original.keys() | candidate.keys())
            or any(original[i] != candidate[i] for i in shared)):
        raise ValueError("unmatched retest roster or shared observation")
    return dict(reserved=len(reserved), low_available=flags.count("l"), shared=len(shared),
                A_low=sum(flags[i] == "l" for i in original), B8_low=sum(flags[i] == "l" for i in candidate))


def score(batch, rows, refs, limits):
    seeds = BATCHES[batch]
    if set(rows) != {session_id(s,c) for s in seeds for c in CONDITIONS} or set(refs) != set(map(str, seeds)):
        raise ValueError("wrong reference or decision roster")
    for profiles in refs.values():
        if set(profiles) != {"balanced", "left", "right"}:
            raise ValueError("unexpected content roster")
        for role in ("old", "world"):
            mirror = str.maketrans("CBLR", "BCRL")
            if [s.translate(mirror) for s in profiles["left"][role]] != profiles["right"][role]:
                raise ValueError("left and right content are not paired mirrors")
    sessions, conditions = {}, {}
    by_channel = {"baseline": Counter(), "bias": Counter()}
    for cond, (channel, kind) in CONDITIONS.items():
        totals, world_totals, allocation = Counter(), Counter(), Counter()
        for seed in seeds:
            sid = session_id(seed, cond)
            row, ref = rows[sid], refs[str(seed)][kind]
            if kind == "balanced":
                reference(ref)
            else:
                skewed_reference(ref, kind)
            dispatch = verify(row, sid, seed, limits)
            answers = (row["A"]["answers"], row["B8"]["answers"])
            changed = transitions(*answers, ref["old"])
            totals.update(changed)
            world_totals.update(transitions(*answers, ref["world"]))
            allocation.update(dispatch)
            sessions[sid] = dict(seed=seed, condition=cond, allocation=dispatch, old=summarize(changed))
        conditions[cond] = dict(old=summarize(totals), world=summarize(world_totals), allocation=allocation)
        by_channel[channel].update(totals)
    channels = {ch: summarize(changes) for ch, changes in by_channel.items()}
    checks = {ch: channel_pass(data) for ch, data in channels.items()}
    return dict(channels=channels, checks=checks, passed=all(checks.values()), by_condition=conditions,
                by_session=sessions, sends_per_scene_per_arm=256, retests_per_scene_per_arm=64)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "receipts", "profile", "fit_receipt", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    limits, pin = load_profile(args.profile, args.fit_receipt)
    if pin != PROFILE_SHA:
        raise ValueError("wrong preregistered calibration")
    batches = {b: score(b, *load_sealed(args.directory / b, args.receipts / b / "receipt.json"), limits) for b in BATCHES}
    result = dict(profile_sha=pin, batches=batches, consider_adoption=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
