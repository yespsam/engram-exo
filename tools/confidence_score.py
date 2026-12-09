"""Recompute sealed risk flags and ascertain first-delivery errors against independent references."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from engram.cartridge import atomic_write
from engram.probe_reader import sole_gaps
from tools.codebook_design import CONDITIONS
from tools.confidence_rules import BATCHES, grade, load_profile
from tools.episode_score import compare
from tools.probe_design import session_id, unpack
from tools.probe_score import reference, verify_arm
from tools.retry_score import load_sealed
from tools.screen_score import skewed_reference


def counts():
    return Counter(low=0, low_wrong=0, other=0, other_wrong=0)


def tally(first, flags, labels, indices):
    result = counts()
    for i in indices:
        if first[i] in "LR":
            group = {"l": "low", "o": "other"}[flags[i]]
            result[group] += 1
            result[group + "_wrong"] += int(first[i] != labels[i])
    return result


def difference(count):
    # Numerator and denominator for (low error rate minus other error rate).
    return (count["low_wrong"] * count["other"] - count["other_wrong"] * count["low"],
            count["low"] * count["other"])


def higher(count):
    numerator, denominator = difference(count)
    return denominator > 0 and numerator > 0


def gates(strata, wins):
    total = strata["all"]
    n = total["low"] + total["other"]
    diff, denom = difference(total)
    return dict(both_groups_at_least_50=min(total["low"], total["other"]) >= 50,
                at_least_10_errors=total["low_wrong"] + total["other_wrong"] >= 10,
                coverage_10_to_40=n > 0 and 10*n <= 100*total["low"] <= 40*n,
                gap_at_least_5pp=denom > 0 and 100*diff >= 5*denom,
                six_winning_scenes=wins >= 6,
                higher_in_L=higher(strata["L"]), higher_in_R=higher(strata["R"]))


def verify(row, session, seed, limits, pin):
    margin, cold = row["margin"], row["cold"]
    if (margin["profile_sha"] != pin or margin["first_sha"] != cold["first_sha"]
            or not re.fullmatch("[a-f0-9]{64}", margin["wave_sha"])):
        raise ValueError("incorrect profile, first archive or waveform digest")
    first, flags = grade(margin["scores"], limits)
    if first != cold["first"] or flags != margin["flags"]:
        raise ValueError("archived reading or sealed risk flag differs from margins")
    if cold["id"] != session + "-A" or verify_arm(cold, "A", seed) != 256:
        raise ValueError("wrong cold session, retest allocation or budget")
    return first, flags


def score(batch, rows, refs, limits, pin):
    seeds = BATCHES[batch]
    if set(refs) != set(map(str, seeds)) or set(rows) != {session_id(s,c) for s in seeds for c in CONDITIONS}:
        raise ValueError("unexpected session or reference roster")
    mirror = str.maketrans("CBLR", "BCRL")
    for profiles in refs.values():
        if set(profiles) != {"balanced", "left", "right"}:
            raise ValueError("wrong content roster")
        for role in ("world", "old"):
            if [s.translate(mirror) for s in profiles["left"][role]] != profiles["right"][role]:
                raise ValueError("content controls not mirrored")
    totals, checks, sessions = {}, {}, {}
    for condition, (channel, profile) in CONDITIONS.items():
        strata, statuses = defaultdict(counts), Counter()
        old_episodes, world_episodes = Counter(), Counter()
        wins = 0
        for seed in seeds:
            sid = session_id(seed, condition)
            row, ref = rows[sid], refs[str(seed)][profile]
            first, flags = verify(row, sid, seed, limits, pin)
            world, old = reference(ref) if profile == "balanced" else skewed_reference(ref, profile)
            labels = "".join(ref["old"]).translate(str.maketrans("CB", "LR"))
            siblings = {i // 3 for i in sole_gaps(first)}
            groups = {"all": range(len(first)), "single_gap_siblings": [i for i in range(len(first)) if i//3 in siblings],
                      "L": [i for i,c in enumerate(first) if c == "L"], "R": [i for i,c in enumerate(first) if c == "R"]}
            field_counts = {name: tally(first, flags, labels, indices) for name, indices in groups.items()}
            for name, counted in field_counts.items():
                strata[name].update(counted)
            wins += int(higher(field_counts["all"]))
            observed = [unpack(code) for code in row["cold"]["answers"]]
            old_final = compare(old, observed)["episodes"]
            world_final = compare(world, observed)["episodes"]
            old_episodes.update(old_final)
            world_episodes.update(world_final)
            statuses.update(first)
            sessions[sid] = dict(seed=seed, condition=condition, strata=field_counts,
                                 first_statuses=dict(Counter(first)), old_final=old_final, world_final=world_final)
        totals[condition] = dict(strata=dict(strata), first_statuses=statuses, winning_scenes=wins,
                                 old_final=old_episodes, world_final=world_episodes)
        if profile == "balanced":
            checks[channel] = gates(strata, wins)
    return dict(totals=totals, checks=checks, by_session=sessions,
                passed=all(all(c.values()) for c in checks.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("directory", "receipts", "profile", "fit_receipt", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    limits, pin = load_profile(args.profile, args.fit_receipt)
    fitted = counts()
    for block in json.loads(args.profile.read_bytes())["blocks"]:
        first, flags = grade(block["scores"], limits)
        fitted.update(tally(first, flags, block["known"], range(len(first))))
    batches = {b: score(b, *load_sealed(args.directory/b, args.receipts/b/"receipt.json"), limits, pin) for b in BATCHES}
    result = dict(profile_sha=pin, limits=limits, calibration=fitted, batches=batches,
                  advance=all(b["passed"] for b in batches.values()))
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
