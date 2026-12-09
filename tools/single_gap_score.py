"""Verify the sealed paired allocations and compare archive-only answers with the old instance."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.probe_reader import N, SINGLE_GAP, sole_gaps
from tools.episode_score import compare
from tools.probe_design import session_id, unpack
from tools.probe_score import reference, verify_arm
from tools.recode_episode_score import field_origins
from tools.retry_score import load_sealed
from tools.screen_score import skewed_reference
from tools.single_gap_design import ARMS, BATCHES, CONDITIONS


def verify_pair(row, session, seed):
    arms = row["arms"]
    if set(arms) != set(ARMS):
        raise ValueError("incorrect policy roster")
    original, candidate = (arms[arm] for arm in ARMS)
    if (original["first_sha"], original["first"]) != (candidate["first_sha"], candidate["first"]):
        raise ValueError("policies did not read the same first bank")
    for arm, record in arms.items():
        if record["id"] != f"{session}-{arm}" or verify_arm(record, arm, seed) != 256:
            raise ValueError("cold session or send budget differs")
    first_retests, other_retests = (dict(zip(r["retests"], r["second"])) for r in (original, candidate))
    shared = first_retests.keys() & other_retests.keys()
    if any(first_retests[i] != other_retests[i] for i in shared):
        raise ValueError("different observations of a shared retest")
    if (row["waves"]["ids"] != sorted(first_retests.keys() | other_retests.keys())
            or not re.fullmatch("[a-f0-9]{64}", row["waves"]["sha256"])):
        raise ValueError("waveform union differs")
    eligible = sole_gaps(original["first"])
    return dict(sole_gaps=len(eligible), shared_retests=len(shared),
                original_sole_retests=len(eligible & first_retests.keys()),
                candidate_sole_retests=len(eligible & other_retests.keys()))


def outcome(answer, old):
    if "?" in answer:
        return "incomplete"
    return "exact" if answer == old else "complete_wrong"


def transitions(original, candidate, old):
    if len(original) != len(candidate) or len(old) != len(original):
        raise ValueError("paired answers and references differ in length")
    return Counter(f"{outcome(a, ref)}_to_{outcome(b, ref)}" for a, b, ref in zip(original, candidate, old))


def gates(totals):
    checks = {}
    gains, errors = Counter(), Counter()
    for condition, (channel, _) in CONDITIONS.items():
        a, b = (totals[condition]["arms"][arm]["old_to_new"]["episodes"] for arm in ARMS)
        delta = b["exact"] - a["exact"]
        checks[f"{condition}/exact_preserved"] = delta >= 0
        gains[channel] += delta
        errors[channel] += b["complete_wrong"] - a["complete_wrong"]
    checks["normal_gain_at_least_32"] = gains["baseline"] >= 32
    for channel in ("baseline", "bias"):
        checks[f"{channel}/complete_wrong_bounded"] = errors[channel] <= 0
    return checks


def score(batch, rows, refs):
    seeds = BATCHES[batch]
    if set(rows) != {session_id(s, c) for s in seeds for c in CONDITIONS} or set(refs) != set(map(str, seeds)):
        raise ValueError("unexpected session or reference roster")
    for profiles in refs.values():
        if set(profiles) != {"balanced", "left", "right"}:
            raise ValueError("wrong content roster")
        for role in ("world", "old"):
            mirrored = [v.translate(str.maketrans("CBLR", "BCRL")) for v in profiles["left"][role]]
            if mirrored != profiles["right"][role]:
                raise ValueError("skewed references not mirrored")
    totals, sessions = {}, {}
    for condition, (_, profile) in CONDITIONS.items():
        worlds, olds = [], []
        all_answers = {arm: [] for arm in ARMS}
        all_counts, all_changes = Counter(), Counter()
        for seed in seeds:
            session = session_id(seed, condition)
            row = rows[session]
            counts = verify_pair(row, session, seed)
            ref = refs[str(seed)][profile]
            world, old = reference(ref) if profile == "balanced" else skewed_reference(ref, profile)
            worlds.extend(world)
            olds.extend(old)
            old_codes = ref["old"]
            changes = transitions(row["arms"]["A"]["answers"], row["arms"][SINGLE_GAP]["answers"], old_codes)
            per_arm = {}
            for arm, record in row["arms"].items():
                answers = [unpack(s) for s in record["answers"]]
                per_arm[arm] = compare(old, answers)["episodes"]
                all_answers[arm].extend(answers)
            sessions[session] = dict(seed=seed, condition=condition, allocation=counts,
                                     transitions=changes, episodes=per_arm)
            all_counts.update(counts)
            all_changes.update(changes)
        arms = {arm: dict(old_to_new=compare(olds, answers), world_to_new=compare(worlds, answers),
                          field_origins=field_origins(worlds, olds, answers)) for arm, answers in all_answers.items()}
        totals[condition] = dict(arms=arms, allocation=all_counts, transitions=all_changes)
    checks = gates(totals)
    return dict(episodes_per_condition=N*len(seeds), sends_per_arm_per_condition=256*len(seeds),
                totals=totals, by_session=sessions, checks=checks, passed=all(checks.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("directory", "receipts", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    batches = {b: score(b, *load_sealed(args.directory / b, args.receipts / b / "receipt.json")) for b in BATCHES}
    result = dict(batches=batches, advance=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
