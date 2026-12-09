"""Verify the sealed probe decisions and score each batch against separately saved old/world records."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.probe_reader import ARMS, IDS, N, SINGLE_GAP, allocation, compact_answers
from tools.episode_score import compare
from tools.probe_design import BATCHES, CONDITIONS, session_id, unpack
from tools.recode_episode_score import field_origins
from tools.retry_score import load_sealed


def reference(ref):
    allowed = {"".join(row) for row in product("CB", "LR", "LR")}
    world, old = ref["world"], ref["old"]
    if Counter(world) != {code: N // 8 for code in allowed} or len(old) != N:
        raise ValueError("world or sender roster differs")
    for i, (w, o) in enumerate(zip(world, old)):
        if o not in allowed or w[0] != o[0] or w[2] != o[2] or (w[1] != o[1]) != (i % 4 == 0):
            raise ValueError("old recall differs from scheduled control")
    return list(map(unpack, world)), list(map(unpack, old))


def verify_arm(row, arm, seed):
    probes = row["probe"]
    flag, reverse, chosen = allocation(row["first"], str(seed), arm, probes)
    if row["retests"] != chosen:
        raise ValueError("wrong retest allocation")
    if row["flag"] != flag or row["reverse"] is not reverse:
        raise ValueError("switch disagrees with probe evidence")
    if row["answers"] != compact_answers(row["first"], chosen, row["second"], reverse):
        raise ValueError("cold answers disagree with physical readings")
    pins = [row["first_sha"], row["second_sha"]]
    if arm in ("A", SINGLE_GAP):
        if row["probe_sha"] is not None:
            raise ValueError("unexpected probe archive")
    else:
        pins.append(row["probe_sha"])
    if not all(isinstance(pin, str) and re.fullmatch("[a-f0-9]{64}", pin) for pin in pins):
        raise ValueError("missing archive digest")
    return len(IDS) + len(chosen) + (len(probes) if probes is not None else 0)


def verify_pairing(records):
    if len({(r["first_sha"], r["first"]) for r in records.values()}) != 1:
        raise ValueError("arms have different originals")
    f, p = records["F"], records["P"]
    if (f["probe_sha"], f["probe"]) != (p["probe_sha"], p["probe"]):
        raise ValueError("paid arms have different probes")
    a = dict(zip(records["A"]["retests"], records["A"]["second"]))
    if any(a.get(i) != c for i, c in zip(f["retests"], f["second"])):
        raise ValueError("fixed arms have different matched retests")
    if not p["reverse"] and (p["retests"], p["second"]) != (f["retests"], f["second"]):
        raise ValueError("untriggered arm differs from paid control")


def gate(totals, detection, sessions):
    a, p = (totals["bias"][arm]["old_to_new"]["episodes"] for arm in ("A", "P"))
    base = totals["baseline"]
    return dict(bias_more_exact=p["exact"] - a["exact"] >= 4 * sessions,
                bias_complete_wrong_bounded=p["complete_wrong"] <= a["complete_wrong"],
                baseline_exact_preserved=base["P"]["old_to_new"]["episodes"]["exact"] >=
                                         base["A"]["old_to_new"]["episodes"]["exact"],
                baseline_false_triggers_bounded=detection["false_triggers"] <= 1,
                bias_direction_detected=detection["correct_direction"] >= 6)


def score(batch, rows, refs):
    seeds = BATCHES[batch]
    roster = {session_id(s, c)+"-"+arm for s in seeds for c in CONDITIONS for arm in ARMS}
    if set(rows) != roster or set(refs) != set(map(str, seeds)):
        raise ValueError("decision and reference roster differ from protocol")
    worlds, olds = [], []
    for seed in seeds:
        world, old = reference(refs[str(seed)])
        worlds.extend(world)
        olds.extend(old)
    detection = dict(false_triggers=0, no_false_trigger=0, correct_direction=0, wrong_direction=0, missed=0)
    totals, sessions = {}, {}
    for condition in CONDITIONS:
        combined = {arm: [] for arm in ARMS}
        for seed in seeds:
            session = session_id(seed, condition)
            records = {arm: rows[f"{session}-{arm}"] for arm in ARMS}
            old = list(map(unpack, refs[str(seed)]["old"]))
            per_arm = {}
            for arm, row in records.items():
                used = verify_arm(row, arm, seed)
                if used != 256:
                    raise ValueError("incorrect total send budget")
                answers = list(map(unpack, row["answers"]))
                combined[arm].extend(answers)
                per_arm[arm] = dict(sends=used, episodes=compare(old, answers)["episodes"])
            verify_pairing(records)
            flag = records["P"]["flag"]
            if condition == "baseline":
                detection["false_triggers" if flag else "no_false_trigger"] += 1
            elif flag is None:
                detection["missed"] += 1
            else:
                expected = "right" if seed % 2 else "left"
                detection["correct_direction" if flag == expected else "wrong_direction"] += 1
            sessions[session] = dict(seed=seed, condition=condition, probe=records["P"]["probe"], flag=flag, arms=per_arm)
        totals[condition] = {arm: dict(old_to_new=compare(olds, values), world_to_new=compare(worlds, values),
                                       field_origins=field_origins(worlds, olds, values)) for arm, values in combined.items()}
    checks = gate(totals, detection, len(seeds))
    return dict(episodes_per_condition=len(olds), sends_per_arm_condition=len(seeds)*256,
                detection=detection, totals=totals, by_session=sessions, checks=checks, passed=all(checks.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipts", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    batches = {b: score(b, *load_sealed(args.directory / b, args.receipts / b / "receipt.json")) for b in BATCHES}
    result = dict(batches=batches, advance=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
