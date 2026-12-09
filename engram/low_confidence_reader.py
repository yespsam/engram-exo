"""Recover a B8 scene using verified cold banks and a first-only risk flag sidecar."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from engram.codebook_reader import first_bank
from engram.downstream import consume
from engram.probe_reader import IDS, N, STATUS, bound_session, compact_answers, symbol
from engram.recode_episode_reader import index_bank
from engram.retest_policy import selection

PROFILE_SHA = "0b3e3600763f920b17aa1bdc4ab7fa2517be11cc349b775db65659b6762e1680"
RESERVE = 8


def flag_bytes(first_sha, flags):
    sidecar = dict(first_sha=first_sha, profile_sha=PROFILE_SHA, flags=flags)
    return (json.dumps(sidecar, separators=(",", ":")) + "\n").encode()


def decode_flags(raw, first_sha):
    obj = json.loads(raw)
    if not isinstance(obj, dict) or not isinstance(obj.get("flags"), str) or raw != flag_bytes(first_sha, obj["flags"]):
        raise ValueError("invalid flag file or first-bank binding")
    return obj["flags"]


def choose(statuses, flags, unit):
    if len(statuses) != len(IDS) or len(flags) != len(IDS):
        raise ValueError("incomplete first status or flag roster")
    eligible = set()
    for i, (status, flag) in enumerate(zip(statuses, flags)):
        if status not in STATUS.values() or flag not in ("l", "o", ".") or (status == "delivered") != (flag != "."):
            raise ValueError("flag and delivery status disagree")
        if flag == "l":
            eligible.add(i)
    salt = "probe-unit-" + unit
    reserved = selection(statuses, min(RESERVE, len(eligible)), salt, prioritize=False, priority_indices=eligible)
    selected = selection(statuses, N, salt, prioritize=True, priority_indices=set(reserved))
    return reserved, selected


def read(first_dir, second_dir, sidecar):
    session, unit, first, first_sha = first_bank(first_dir, False)
    raw = sidecar.read_bytes()
    flags = decode_flags(raw, first_sha)
    reserved, selected = choose([STATUS[c] for c in first], flags, unit)
    flag_sha = sha256(raw).hexdigest()
    bank = consume(second_dir)
    second_session, retests = index_bank(bank)
    if second_session != bound_session(session, "B8", first_sha, flag_sha):
        raise ValueError("retest bank does not bind to first bank and risk flags")
    if set(retests) != {IDS[i] for i in selected}:
        raise ValueError("retest roster differs from B8 allocation")
    second = "".join(symbol(retests[IDS[i]]) for i in selected)
    return dict(id=session + "-B8", first=first, first_sha=first_sha, flag_sha=flag_sha, reserved=reserved,
                retests=selected, second=second, second_sha=bank["archive_sha256"],
                answers=compact_answers(first, selected, second, False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("first", "second", "flags"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    try:
        result = read(args.first, args.second, args.flags)
    except (ValueError, OSError) as exc:
        cli.exit(2, f"low-confidence reader: {exc}\n")
    print(json.dumps(result, separators=(",", ":")))
