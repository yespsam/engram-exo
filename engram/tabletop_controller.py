"""Choose a single body-relative reach per trial from a verified cold archive."""
import argparse
import json
from pathlib import Path

from engram.downstream import consume
from engram.event_affect_reader import FILES, ledger
from engram.probe_reader import IDS


def decide(directory, facing):
    if facing not in ("near", "far"):
        raise ValueError("unknown workbench pose")
    if directory is None:
        return dict(image=None, commands="L" * len(IDS))
    if {p.name for p in directory.iterdir()} != set(FILES):
        raise ValueError("expected only the cold archive, packets and manifest")
    bank = consume(directory)
    labels = {None: "?", "left": "L", "right": "R"}
    locations = "".join(labels[event.get("action")] for event in bank["events"])
    if ledger(locations) != (directory / "packets.asend.jsonl").read_bytes():
        raise ValueError("unexpected slot roster, status or metadata")
    commands = locations if facing == "near" else locations.translate(str.maketrans("LR", "RL"))
    return dict(image=bank["archive_sha256"], commands=commands)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("facing", choices=("near", "far"))
    source = cli.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path)
    source.add_argument("--empty", action="store_true")
    args = cli.parse_args()
    try:
        print(json.dumps(decide(args.archive, args.facing)))
    except (OSError, ValueError, KeyError) as exc:
        cli.exit(2, f"tabletop controller: {exc}\n")
