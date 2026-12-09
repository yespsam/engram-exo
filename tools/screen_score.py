"""Verify the pre-probe routing receipt and score the three policies on paired old/world references."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from engram.cartridge import atomic_write
from engram.probe_reader import IDS, N
from engram.screen_reader import needs_probe
from tools.episode_score import compare
from tools.probe_design import session_id, unpack
from tools.probe_score import reference, verify_arm
from tools.recode_episode_score import field_origins
from tools.retry_score import load_sealed
from tools.screen_design import BATCHES, HEALTHY, PROFILE

ARMS = ("A", "P", "G")


def skewed_reference(ref, side):
    items, positions = ("CCCB", "LLLR") if side == "left" else ("BBBC", "RRRL")
    counts = Counter("".join(t) for t in product(items, positions, positions))
    old, world = ref["old"], ref["world"]
    if Counter(old) != counts or len(world) != N:
        raise ValueError("skewed sender content differs from the 3:1 design")
    for i, (w, o) in enumerate(zip(world, old)):
        first = {"L": "R", "R": "L"}[o[1]] if i % 4 == 0 else o[1]
        if w != o[0] + first + o[2]:
            raise ValueError("world and old error control differ")
    return list(map(unpack, world)), list(map(unpack, old))


def verify_scene(session, seed, row):
    a, p, g = (row[k] for k in ARMS)
    for arm, record in (("A", a), ("P", p)):
        if record["id"] != session+"-"+arm or verify_arm(record, arm, seed) != 256:
            raise ValueError("wrong control session or budget")
    if (a["first_sha"], a["first"]) != (p["first_sha"], p["first"]):
        raise ValueError("control arms used different originals")
    if not p["reverse"]:
        ordinary = dict(zip(a["retests"], a["second"]))
        if any(ordinary.get(i) != code for i, code in zip(p["retests"], p["second"])):
            raise ValueError("ordinary retests differ on matched trials")
    paid = needs_probe(a["first"])
    if row["dispatch"] != dict(session=session, first_sha=a["first_sha"], paid=paid):
        raise ValueError("pre-probe routing is inconsistent with the original readings")
    arm = "P" if paid else "A"
    branch = row[arm]
    same = ("first_sha", "probe_sha", "second_sha", "answers", "flag")
    if g["path"] != arm or any(g[key] != branch[key] for key in same):
        raise ValueError("independent cold answer or evidence differs from chosen route")
    if (g["probes_used"], g["content_retests"]) != (len(branch["probe"] or ""), len(branch["second"])):
        raise ValueError("screened path used a different budget")


def checks(totals):
    bias = totals["bias"]
    a, g = (bias["arms"][arm]["old_to_new"]["episodes"] for arm in ("A", "G"))
    result = dict(bias_gain=g["exact"] - a["exact"] >= 32, bias_complete_wrong_bounded=g["complete_wrong"] <= a["complete_wrong"],
                  bias_direction_identified=bias["correct_direction"] >= 6)
    for c in HEALTHY:
        data = totals[c]
        a, g = (data["arms"][arm]["old_to_new"]["episodes"] for arm in ("A", "G"))
        result[c + "_exact_preserved"] = g["exact"] >= a["exact"]
        result[c + "_probe_cost_bounded"] = data["screened"] <= 2
        result[c + "_false_switches_bounded"] = data["switched"] <= 1
    return result


def score(batch, rows, refs):
    seeds = BATCHES[batch]
    if set(rows) != {session_id(s, c) for s in seeds for c in PROFILE} or set(refs) != set(map(str, seeds)):
        raise ValueError("unexpected decision or reference roster")
    for seed in seeds:
        ref = refs[str(seed)]
        if set(ref) != set(PROFILE.values()):
            raise ValueError("unexpected content profiles")
        mirror = str.maketrans("CBLR", "BCRL")
        for key in ("world", "old"):
            if [v.translate(mirror) for v in ref["left"][key]] != ref["right"][key]:
                raise ValueError("content controls are not paired mirrors")
        probes = [rows[session_id(seed, c)]["P"]["probe"] for c in HEALTHY]
        if len(set(probes)) != 1:
            raise ValueError("normal control probes differ for the same matched noise")
    totals, sessions = {}, {}
    for condition, profile in PROFILE.items():
        worlds, olds = [], []
        predictions = {arm: [] for arm in ARMS}
        budgets = {arm: Counter() for arm in ARMS}
        screened = switched = correct = opposite = 0
        for seed in seeds:
            sid = session_id(seed, condition)
            row = rows[sid]
            verify_scene(sid, seed, row)
            ref = refs[str(seed)][profile]
            world, old = reference(ref) if profile == "balanced" else skewed_reference(ref, profile)
            worlds.extend(world)
            olds.extend(old)
            per_arm = {}
            for arm in ARMS:
                record = row[arm]
                answers = list(map(unpack, record["answers"]))
                predictions[arm].extend(answers)
                probes = record["probes_used"] if arm == "G" else len(record["probe"] or "")
                retests = record["content_retests"] if arm == "G" else len(record["second"])
                budgets[arm].update(first=len(IDS), probes=probes, retests=retests, total=len(IDS)+probes+retests)
                per_arm[arm] = compare(old, answers)["episodes"]
            paid = row["dispatch"]["paid"]
            flag = row["G"]["flag"]
            screened += int(paid)
            switched += int(flag is not None)
            if condition == "bias" and flag is not None:
                expected = "right" if seed % 2 else "left"
                correct += int(flag == expected)
                opposite += int(flag != expected)
            first = row["A"]["first"]
            sessions[sid] = dict(seed=seed, condition=condition, first_left=first.count("L"), first_right=first.count("R"),
                                 paid=paid, flag=flag, probes=row["G"]["probes_used"],
                                 content_retests=row["G"]["content_retests"], episodes=per_arm)
        stats = {arm: dict(old_to_new=compare(olds, answers), world_to_new=compare(worlds, answers),
                           field_origins=field_origins(worlds, olds, answers), sends=budgets[arm])
                 for arm, answers in predictions.items()}
        totals[condition] = dict(arms=stats, screened=screened, switched=switched)
        if condition == "bias":
            totals[condition].update(correct_direction=correct, opposite_direction=opposite, missed=len(seeds)-switched)
    verdict = checks(totals)
    return dict(episodes_per_condition=N*len(seeds), sessions_per_condition=len(seeds),
                totals=totals, by_session=sessions, checks=verdict, passed=all(verdict.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipts", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    batches = {b: score(b, *load_sealed(args.directory / b, args.receipts / b / "receipt.json")) for b in BATCHES}
    result = dict(batches=batches, advance=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
