"""Separate scoring of the environment, the old instance's recall and the new archive-only answers."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from engram.cartridge import atomic_write
from engram.episode_reader import EPISODES, FIELDS
from tools.retry_score import load_sealed, outcome


def compare(source, observed):
    by_field = {field: dict(correct=0, wrong=0, undelivered=0) for field in FIELDS}
    episodes = dict(exact=0, complete_wrong=0, incomplete=0)
    order = dict(correct=0, reversed=0, other_known=0, unknown=0)
    for ref, answer in zip(source, observed):
        for f in FIELDS:
            by_field[f][outcome(answer[f], ref[f])] += 1
        if None in answer.values():
            episodes["incomplete"] += 1
        else:
            episodes["exact" if ref == answer else "complete_wrong"] += 1
        if ref["first"] != ref["last"]:
            positions = (answer["first"], answer["last"])
            wanted = (ref["first"], ref["last"])
            if None in positions:
                order["unknown"] += 1
            elif positions == wanted:
                order["correct"] += 1
            elif positions == wanted[::-1]:
                order["reversed"] += 1
            else:
                order["other_known"] += 1
    return dict(fields=by_field, episodes=episodes, order_on_moves=order)


def validate(answers, *, allow_missing):
    if not isinstance(answers, list) or len(answers) != EPISODES:
        raise ValueError("incomplete episode coverage")
    for answer in answers:
        if set(answer) != set(FIELDS):
            raise ValueError("wrong episode fields")
        for field in FIELDS:
            values = ("cup", "ball") if field == "object" else ("left", "right")
            if answer[field] not in values and not (allow_missing and answer[field] is None):
                raise ValueError("invalid episode answer")


def score(rows, references):
    if set(rows) != {"handoff-baseline", "handoff-bias"}:
        raise ValueError("missing or unexpected condition")
    world, old = ([r[role] for r in references] for role in ("world", "old"))
    validate(world, allow_missing=False)
    validate(old, allow_missing=False)
    balanced = {values: 4 for values in product(("cup", "ball"), ("left", "right"), ("left", "right"))}
    if Counter(tuple(r[f] for f in FIELDS) for r in world) != balanced:
        raise ValueError("environment histories differ from design")
    for i, (actual, remembered) in enumerate(zip(world, old)):
        if (actual["object"] != remembered["object"] or actual["last"] != remembered["last"]
                or (actual["first"] != remembered["first"]) != (i % 4 == 0)):
            raise ValueError("old recall control differs from design")
    report = dict(episodes=EPISODES, sends_per_condition=128, world_to_old=compare(world, old))
    for condition, record in rows.items():
        new = record["answers"]
        validate(new, allow_missing=True)
        report[condition] = dict(old_to_new=compare(old, new), world_to_new=compare(world, new))
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipt", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    result = score(*load_sealed(args.directory, args.receipt))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
