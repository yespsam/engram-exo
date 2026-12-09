"""Recover mixed-map or ordinary episode fields from verified cold banks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from engram.downstream import consume
from engram.probe_reader import IDS, STATUS, allocation, bound_session, compact_answers, ordered_probes, symbol
from engram.recode_episode_reader import FIELDS, index_bank
from engram.screen_reader import needs_probe

ARMS = ("A", "G", "M", "D")
SWAP = str.maketrans("LR", "RL")


def first_map(unit):
    mask = [False] * len(IDS)
    for q in range(len(FIELDS)):
        indices = range(q, len(IDS), len(FIELDS))
        rank = sorted(indices, key=lambda i: sha256(f"first-map-v1/{unit}/{IDS[i]}".encode()).digest())
        for i in rank[:len(rank)//2]:
            mask[i] = True
    return mask


def remap(codes, indices, mask):
    if len(codes) != len(indices) or any(c not in STATUS for c in codes):
        raise ValueError("invalid physical field readings")
    return "".join(c.translate(SWAP) if mask[i] else c for i, c in zip(indices, codes))


def groups(first, mask):
    if len(first) != len(IDS) or len(mask) != len(IDS) or any(c not in STATUS for c in first):
        raise ValueError("invalid first-map roster")
    return [{c: sum(code == c and flipped == group for code, flipped in zip(first, mask)) for c in STATUS}
            for group in (False, True)]


def suspicion(counts):
    directions = []
    for group in counts:
        left, right = group["L"], group["R"]
        n = left + right
        if n < 48 or 4 * max(left, right) < 3 * n:
            return None
        directions.append("left" if left > right else "right")
    return directions[0] if directions[0] == directions[1] else None


def routing(first, unit, arm):
    if arm not in ARMS:
        raise ValueError("unknown policy")
    mixed = arm in ("M", "D")
    mask = first_map(unit) if mixed else [False]*len(IDS)
    counts = groups(first, mask)
    paid = (arm == "D" and suspicion(counts) is not None) or (arm == "G" and needs_probe(first))
    return mask, counts, paid


def archive_tag(mixed, paid):
    if mixed:
        return "mixed-v1-paid" if paid else "mixed-v1-free"
    return "P" if paid else "A"


def first_bank(directory, mixed):
    bank = consume(directory)
    session, fields = index_bank(bank)
    prefix = "m" if mixed else "u"
    match = re.fullmatch(prefix + r"([0-9]+)-[0-9a-f]{12}", session)
    if not match or set(fields) != set(IDS):
        raise ValueError("unexpected mapping or incomplete first bank")
    return session, match.group(1), "".join(symbol(fields[t]) for t in IDS), bank["archive_sha256"]


def read(arm, first_dir, second_dir, probe_dir=None):
    mixed = arm in ("M", "D")
    session, unit, first, first_sha = first_bank(first_dir, mixed)
    mask, counts, paid = routing(first, unit, arm)
    if paid != (probe_dir is not None):
        raise ValueError("probe evidence does not match first-only screen")
    probe, probe_sha = None, None
    if paid:
        bank = consume(probe_dir)
        probe, probe_sha = ordered_probes(bank, session), bank["archive_sha256"]
    flag, reverse, selected = allocation(first, unit, "P" if paid else "A", probe)
    bank = consume(second_dir)
    bound, retests = index_bank(bank)
    if bound != bound_session(session, archive_tag(mixed, paid), first_sha, probe_sha):
        raise ValueError("retest bank does not bind to the first map and probe")
    if set(retests) != {IDS[i] for i in selected}:
        raise ValueError("unexpected retest fields")
    second = "".join(symbol(retests[IDS[i]]) for i in selected)
    answers = compact_answers(remap(first, range(len(IDS)), mask), selected, remap(second, selected, mask), reverse)
    return dict(id=f"{session}-{arm}", first_sha=first_sha, second_sha=bank["archive_sha256"], probe_sha=probe_sha,
                first=first, second=second, retests=selected, probe=probe, flag=flag, reverse=reverse,
                groups=counts, answers=answers)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("arm", choices=ARMS)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    cli.add_argument("--probe", type=Path)
    args = cli.parse_args()
    try:
        result = read(args.arm, args.first, args.second, args.probe)
    except (OSError, ValueError) as exc:
        cli.exit(2, f"codebook reader: {exc}\n")
    print(json.dumps(result, separators=(",", ":")))
