"""Rebuild all four cold policies and score old, world and receiver reports separately."""
import argparse
from collections import Counter
import json
from pathlib import Path

from engram.cartridge import atomic_write
from engram.codebook_reader import ARMS, first_map, remap, routing
from engram.probe_reader import IDS, N
from tools.codebook_design import BATCHES, CONDITIONS
from tools.episode_score import compare
from tools.probe_design import session_id, unpack
from tools.probe_score import reference, verify_arm
from tools.recode_episode_score import field_origins
from tools.retry_score import load_sealed
from tools.screen_score import skewed_reference


def pattern(counts):
    sides = []
    for group in counts:
        left, right = group["L"], group["R"]
        if left + right < 48 or left == right:
            return "indeterminate"
        sides.append("left" if left > right else "right")
    return ("same_" if sides[0] == sides[1] else "flip_") + sides[0]


def verify_scene(row, sid, seed):
    if set(row["dispatch"]) != {"G", "D"}:
        raise ValueError("incomplete pre-probe decisions")
    for arm in ARMS:
        rec = row[arm]
        mixed = arm in ("M", "D")
        session = "m" + sid[1:] if mixed else sid
        mask, counts, paid = routing(rec["first"], str(seed), arm)
        if rec["id"] != f"{session}-{arm}" or rec["groups"] != counts or paid != (rec["probe"] is not None):
            raise ValueError("incorrect session, codebook groups or probe purchase")
        canonical = dict(rec, first=remap(rec["first"], range(len(IDS)), mask),
                         second=remap(rec["second"], rec["retests"], mask))
        if verify_arm(canonical, "P" if paid else "A", seed) != 256:
            raise ValueError("incorrect physical send budget")
        if arm in ("G", "D"):
            decision = dict(session=session, first_sha=rec["first_sha"], paid=paid)
            if row["dispatch"][arm] != decision:
                raise ValueError("pre-probe decision differs from first archive")
            fixed = row["M" if mixed else "A"]
            if (fixed["first"], fixed["first_sha"]) != (rec["first"], rec["first_sha"]):
                raise ValueError("arms did not share their first archive")
            if not paid and any(fixed[k] != rec[k] for k in ("second_sha", "retests", "second", "answers")):
                raise ValueError("unpaid branch differs from its matched control")
    mask = first_map(str(seed))
    for i, (plain, mixed) in enumerate(zip(row["A"]["first"], row["M"]["first"])):
        if not mask[i] and plain != mixed:
            raise ValueError("unchanged physical first signals have different readings")
    if row["G"]["probe"] is not None and row["D"]["probe"] is not None and row["G"]["probe"] != row["D"]["probe"]:
        raise ValueError("paid arms did not receive matched probes")


def gates(totals):
    checks = {}
    healthy_cost = Counter()
    for condition, (channel, _) in CONDITIONS.items():
        s = totals[condition]
        a, d = (s["arms"][arm]["old_to_new"]["episodes"] for arm in ("A", "D"))
        if channel == "baseline":
            tests = dict(exact_preserved=d["exact"] >= a["exact"], probe_cost_bounded=s["paid"] <= 2,
                         false_switches_bounded=s["switched"] <= 1)
            for arm in ("G","D"):
                healthy_cost[arm] += s["arms"][arm]["sends"]["probes"]
        else:
            tests = dict(extra_exact=d["exact"] - a["exact"] >= 32, complete_wrong_bounded=d["complete_wrong"] <= a["complete_wrong"],
                         direction_identified=s["correct_direction"] >= 6)
        checks.update({condition + "/" + k: v for k,v in tests.items()})
    checks["fewer_normal_probes_than_G"] = healthy_cost["D"] < healthy_cost["G"]
    return checks


def score(batch, rows, refs):
    seeds = BATCHES[batch]
    if set(refs) != set(map(str, seeds)) or set(rows) != {session_id(seed,c) for seed in seeds for c in CONDITIONS}:
        raise ValueError("protocol roster differs")
    mirror = str.maketrans("CBLR", "BCRL")
    for seed in seeds:
        profiles = refs[str(seed)]
        if set(profiles) != {"balanced", "left", "right"}:
            raise ValueError("wrong content profile roster")
        for role in ("world", "old"):
            if [c.translate(mirror) for c in profiles["left"][role]] != profiles["right"][role]:
                raise ValueError("content controls not mirrored")
    totals, sessions = {}, {}
    for condition, (channel, profile) in CONDITIONS.items():
        olds, worlds = [], []
        answers = {arm: [] for arm in ARMS}
        costs = {arm: Counter() for arm in ARMS}
        signatures = Counter()
        paid = switched = correct = opposite = 0
        for seed in seeds:
            sid = session_id(seed, condition)
            row = rows[sid]
            verify_scene(row, sid, seed)
            ref = refs[str(seed)][profile]
            world, old = reference(ref) if profile == "balanced" else skewed_reference(ref, profile)
            worlds.extend(world)
            olds.extend(old)
            episodes = {}
            for arm in ARMS:
                r = row[arm]
                recalled = list(map(unpack, r["answers"]))
                answers[arm].extend(recalled)
                cost = len(r["probe"] or "")
                costs[arm].update(first=len(IDS), probes=cost, retests=len(r["retests"]), total=len(IDS)+cost+len(r["retests"]))
                episodes[arm] = compare(old, recalled)["episodes"]
            d = row["D"]
            signature = pattern(d["groups"])
            signatures[signature] += 1
            paid += int(d["probe"] is not None)
            switched += int(d["reverse"])
            if channel == "bias" and d["reverse"]:
                expected = "right" if seed % 2 else "left"
                correct += int(d["flag"] == expected)
                opposite += int(d["flag"] != expected)
            sessions[sid] = dict(seed=seed, condition=condition, codebook_groups=d["groups"], pattern=signature,
                                 purchases={k:row[k]["probe"] is not None for k in ("G","D")},
                                 confirmed={k:row[k]["flag"] for k in ("G","D")}, episodes=episodes)
        arms = {k: dict(old_to_new=compare(olds, v), world_to_new=compare(worlds, v),
                        field_origins=field_origins(worlds, olds, v), sends=costs[k]) for k,v in answers.items()}
        totals[condition] = dict(arms=arms, paid=paid, switched=switched, patterns=signatures)
        if channel == "bias":
            totals[condition].update(correct_direction=correct, opposite_direction=opposite, missed=len(seeds)-switched)
    checks = gates(totals)
    return dict(episodes_per_condition=N*len(seeds), sessions_per_condition=len(seeds), by_session=sessions,
                totals=totals, checks=checks, passed=all(checks.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipts", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    batches = {b: score(b, *load_sealed(args.directory / b, args.receipts / b / "receipt.json")) for b in BATCHES}
    result = dict(batches=batches, advance=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
