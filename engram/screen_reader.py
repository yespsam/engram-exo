"""Decide whether probe evidence is needed using only verified first transmissions."""
import argparse
import json
from pathlib import Path

from engram.downstream import consume
from engram.probe_reader import IDS, STATUS, read, symbol
from engram.recode_episode_reader import index_bank


def needs_probe(first):
    if len(first) != len(IDS) or any(code not in STATUS for code in first):
        raise ValueError("invalid first field readings")
    left, right = first.count("L"), first.count("R")
    valid = left + right
    return valid >= 96 and 4 * max(left, right) >= 3 * valid


def route(first_dir):
    bank = consume(first_dir)
    session, fields = index_bank(bank)
    if set(fields) != set(IDS):
        raise ValueError("incomplete first field roster")
    first = "".join(symbol(fields[trial]) for trial in IDS)
    return dict(session=session, first_sha=bank["archive_sha256"], paid=needs_probe(first))


def read_screened(first_dir, second_dir, probe_dir=None):
    decision = route(first_dir)
    if decision["paid"] != (probe_dir is not None):
        raise ValueError("supplied probe evidence differs from first-only screen")
    arm = "P" if decision["paid"] else "A"
    branch = read(arm, first_dir, second_dir, probe_dir)
    if (branch["first_sha"] != decision["first_sha"] or branch["id"] != decision["session"] + "-" + arm
            or needs_probe(branch["first"]) != decision["paid"]):
        raise ValueError("screen and retest do not share the same first archive")
    return dict(path=arm, first_sha=branch["first_sha"], probe_sha=branch["probe_sha"],
                second_sha=branch["second_sha"], probes_used=len(branch["probe"] or ""),
                content_retests=len(branch["second"]), flag=branch["flag"], answers=branch["answers"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    cli.add_argument("--probe", type=Path)
    args = cli.parse_args()
    try:
        result = read_screened(args.first, args.second, args.probe)
    except (ValueError, OSError) as exc:
        cli.exit(2, f"screen reader: {exc}\n")
    print(json.dumps(result, separators=(",", ":")))
