"""Reconstruct one published planar walk for the public 3-D scene."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.odor_heading import archives, expand, persistent_steps
from tools.odor_walk import DT, rows, seal, walk_positions
from tools.odor_walk_bouts import PINS, PUBLIC, verified_json

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "site/fly-tracks.json"
HEADING_RECEIPT = "929d8464127a44d8dad33606ebb6f27eca7db30825b37af62aaa83c0333be8e2"


def render():
    base = PUBLIC / "initial"
    if seal(base) != verified_json(base / "receipt.json", PINS["initial"]):
        raise ValueError("Source archive or request changed")
    heading = ROOT / "docs/odor-heading"
    pins = verified_json(heading / "receipts.json", HEADING_RECEIPT)
    blind = heading / "initial/blind.jsonl"
    if sha256(blind.read_bytes()).hexdigest() != pins["initial"]["files"]["blind.jsonl"]:
        raise ValueError("Sealed frame ledger changed")
    token = next(r["token"] for r in rows(base / "references.jsonl")
                 if (r["pair"], r["target"], r["arm"]) == (0, 0, "own"))
    request = next(r for r in rows(base / "requests.jsonl") if r["token"] == token)
    ledger = next(r for r in rows(blind) if r["token"] == token)
    memory = archives(base)[request["archive"]]
    seed, side = request["seed"], request["a_side"]
    tracks = {}
    for name, steps in (("baseline", None), ("candidate", persistent_steps(seed))):
        points = [[round(x, 7), round(y, 7)] for x, y in walk_positions(memory, side, seed, steps=steps)]
        if [1 if x == 0 else 2 * int(x * side > 0) for x, _ in points] != expand(ledger[name]):
            raise ValueError(f"Rendered {name} walk differs from the sealed frame ledger")
        tracks[name] = points
    return json.dumps(dict(token=token, fps=round(1 / DT), a_side=side, tracks=tracks),
                      separators=(",", ":"), allow_nan=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = render()
    if args.check:
        if OUTPUT.read_text() != result:
            parser.exit(1, "Reconstructed coordinates differ from site/fly-tracks.json\n")
    else:
        OUTPUT.write_text(result)
