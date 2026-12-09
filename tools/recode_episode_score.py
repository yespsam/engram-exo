"""Score complete archive-only recall and distinguish inherited, introduced and cancelled errors."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.episode_reader import FIELDS
from engram.recode_episode_reader import ARMS, BATCHES, CONDITIONS, N
from tools.episode_score import compare
from tools.retry_score import load_sealed


def validate(rows, missing):
    if len(rows) != N:
        raise ValueError("episode count differs")
    for row in rows:
        if set(row) != set(FIELDS):
            raise ValueError("episode field roster differs")
        for field in FIELDS:
            domain = ("cup", "ball") if field == "object" else ("left", "right")
            if row[field] not in domain and not (missing and row[field] is None):
                raise ValueError("invalid episode field value")


def field_origins(world, old, new):
    counts = dict(faithful_correct=0, inherited_old_error=0, new_error=0, cancelled_old_error=0,
                  missing_old_correct=0, missing_old_wrong=0)
    for actual, sender, receiver in zip(world, old, new):
        for field in FIELDS:
            was_right = actual[field] == sender[field]
            if receiver[field] is None:
                key = "missing_old_correct" if was_right else "missing_old_wrong"
            elif receiver[field] == sender[field]:
                key = "faithful_correct" if was_right else "inherited_old_error"
            else:
                key = "new_error" if was_right else "cancelled_old_error"
            counts[key] += 1
    return counts


def score(batch, rows, refs):
    if set(rows) != {f"mem64-{batch}-{c}-{a}" for c in CONDITIONS for a in ARMS}:
        raise ValueError("unexpected archive roster")
    world, old = ([r[key] for r in refs] for key in ("world", "old"))
    validate(world, False)
    validate(old, False)
    combinations = product(("cup", "ball"), ("left", "right"), ("left", "right"))
    if Counter(tuple(r[f] for f in FIELDS) for r in world) != {combo: N // 8 for combo in combinations}:
        raise ValueError("unbalanced histories")
    for i, (actual, sender) in enumerate(zip(world, old)):
        if (actual["object"] != sender["object"] or actual["last"] != sender["last"]
                or (actual["first"] != sender["first"]) != (i % 4 == 0)):
            raise ValueError("old error schedule differs")
    totals = {}
    for condition in CONDITIONS:
        totals[condition] = {}
        pair = [rows[f"mem64-{batch}-{condition}-{arm}"] for arm in ARMS]
        if (pair[0]["first_archive_sha256"] != pair[1]["first_archive_sha256"]
                or pair[0]["second_archive_sha256"] == pair[1]["second_archive_sha256"]):
            raise ValueError("archive pairing differs")
        for arm, record in zip(ARMS, pair):
            if not all(re.fullmatch("[0-9a-f]{64}", record[k]) for k in ("first_archive_sha256", "second_archive_sha256")):
                raise ValueError("invalid archive digest")
            answers = record["answers"]
            validate(answers, True)
            totals[condition][arm] = dict(old_to_new=compare(old, answers), world_to_new=compare(world, answers),
                                          field_origins=field_origins(world, old, answers))
    def episodes(cond, arm):
        return totals[cond][arm]["old_to_new"]["episodes"]
    bias_a, bias_c = (episodes("bias", a) for a in ARMS)
    checks = dict(bias_gain=bias_c["exact"] - bias_a["exact"] >= 4,
                  bias_complete_wrong_bounded=bias_c["complete_wrong"] <= bias_a["complete_wrong"],
                  baseline_exact_preserved=episodes("baseline", "C")["exact"] >= episodes("baseline", "A")["exact"])
    return dict(episodes=N, sends_per_arm_condition=N * 4, world_to_old=compare(world, old), totals=totals,
                checks=checks, passed=all(checks.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipts", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    batches = {b: score(b, *load_sealed(args.directory / b, args.receipts / b / "receipt.json")) for b in BATCHES}
    result = dict(batches=batches, adopt_c=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
