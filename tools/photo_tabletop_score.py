"""Score the frozen photo transfer, with original photographs as the primary perception denominator."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from engram.cartridge import atomic_write
from tools.event_affect_design import merged
from tools.tabletop_score import batch_score, checked_logs

BATCHES = {"initial": 71101, "replication": 71201}


def read_rosters(root):
    batches = {}
    for batch in BATCHES:
        folder = root/batch
        raw = (folder/"sources.jsonl").read_bytes()
        receipt = json.loads((folder/"source-receipt.json").read_bytes())
        if sha256(raw).hexdigest() != receipt["sources_sha256"]:
            raise ValueError("photo roster hash differs")
        rows = [json.loads(line) for line in raw.splitlines()]
        if len(rows) != 192 or sum(r["x"] < 24 for r in rows) != 96:
            raise ValueError("photo roster is incomplete or unbalanced")
        for r in rows:
            x, _, w, _ = r["box"]
            if r["x"] != int(48*(x+w/2)/r["size"][0]) or min(abs(r["x"]-12),abs(r["x"]-35)) > 4:
                raise ValueError("photo centre differs from annotation")
        batches[batch] = rows
    all_rows = [row for rows in batches.values() for row in rows]
    keys = [lambda r: r["id"], lambda r: r["flickr"].rsplit("/",1)[-1].split("_")[0],
            lambda r: r["jpeg_sha256"], lambda r: r["gray_sha256"]]
    if any(len({key(row) for row in all_rows}) != len(all_rows) for key in keys):
        raise ValueError("repeated source or pixel frame in photograph roster")
    return batches


def score(root, refs):
    batches = {}
    for batch, rows in read_rosters(refs).items():
        folder, pins, seed = root/batch, refs/batch, BATCHES[batch]
        world, senders, _ = checked_logs(folder, pins)
        src = json.loads((pins/"source-receipt.json").read_bytes())
        motor = Random(f"photo-motor/v1/{seed}")
        if world["cameras"] != src["cameras"] or world["placements"]["A"] != [
                [r["x"], motor.randint(-2,2)] for r in rows]:
            raise ValueError("camera stream or placements differ from pinned photographs")
        entry = batch_score(folder, pins, seed)
        entry["photos"] = {}
        for name in ("A","B"):
            audit = {side: dict(correct=0, wrong=0) for side in ("L","R")}
            errors = dict(old_wrong_preserved=0, old_correct_reversed=0, cancelled=0, unknown=0)
            trace = senders[name]["trace"]
            observations = senders[name]["report"]["locations"]
            for (x,_), old, sent in zip(world["placements"][name],observations,merged(trace,seed+40)):
                truth = "L" if x < 24 else "R"
                audit[truth]["correct" if old == truth else "wrong"] += 1
                if sent == "?":
                    errors["unknown"] += 1
                elif old != truth:
                    errors["old_wrong_preserved" if sent == old else "cancelled"] += 1
                elif sent != truth:
                    errors["old_correct_reversed"] += 1
            entry["photos"][name] = dict(by_target_side=audit, wrong_tray_attribution=errors)
        batches[batch] = entry
    return dict(batches=batches, passed=all(v["passed"] for v in batches.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("root","receipts","output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    result = score(args.root, args.receipts)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
