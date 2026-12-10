"""Describe each published unknown using only sealed sender, action and placement logs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from tools.active_send import save
from tools.annotated_handoff_score import FLIP, PRIOR, SEEDS, SOURCE_PIN, WORLDS
from tools.cup_locator_score import layout
from tools.event_affect_design import merged
from tools.tabletop_score import FACES, checked_logs, outcome

# Receipt hashes from seal 1003f39, score hash from c22f5a2.
RECEIPTS = {"initial": "fe2a5f2480df2db2b11f65ec2037a9be93d8c47a75debc029d34493fa257f6fc",
            "replication": "8cdd39b7ade1995694ae2d776dd38dacce67cb739e4e9a507d807f3d9a338657"}
SCORE_HASH = "ffb68363b6eb4331389a74d5544060a56f3fe1343f11c66148cc1f72124861ed"
REASONS = ("no_retest", "no_direction_on_either_attempt", "opposite_delivered_directions")


def pinned(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"hash differs: {path}")
    return json.loads(data)


def unknown_reason(first, second):
    # None means no second attempt; '-' means an actual unknown reading.
    if first in ("x", "-"):
        if second is None:
            return REASONS[0]
        if second in ("x", "-"):
            return REASONS[1]
    if (first, second) in (("L", "R"), ("R", "L")):
        return REASONS[2]
    raise ValueError("these readings cannot merge to unknown")


def world_audit(world, sender, decisions, slots, photos, seed, name, published):
    trace = sender["trace"]
    cold = merged(trace, seed+40)
    second = dict(zip(trace["selected"], trace["second"]))
    own = [d for d in decisions if d["world"] == name and d["arm"] == "own"]
    commands = {d["facing"]: d["commands"] for d in own}
    if (len(own) != 2 or commands != {"near": cold, "far": cold.translate(FLIP)}
            or any(d["image"] != sender["files"]["archive.nor"] for d in own)):
        raise ValueError("merged slots differ from sealed cold actions")
    rows = []
    patterns = Counter()
    reasons = dict.fromkeys(REASONS, 0)
    for i, photo in zip(slots, photos):
        if cold[i] != "?":
            continue
        first, retry = trace["first"][i], second.get(i)
        reason = unknown_reason(first, retry)
        x, drift = world["placements"][name][i]
        side = sender["input_sides"][i]
        if side != "LR"[x >= 24]:
            raise ValueError("source direction differs from placement")
        direct = outcome(x, drift, "near", side)
        reasons[reason] += 1
        patterns[(first, retry)] += 1
        rows.append(dict(slot=i, photo_id=photo["id"], input_side=side,
                         first=first, retested=i in second, second=retry, reason=reason,
                         own_near=commands["near"][i], own_far=commands["far"][i], direct_outcome=direct))
    if len(rows) != published["cold_by_world"][name]["unknown"]:
        raise ValueError("world unknown total differs from the published score")
    # Distinguish lack of a retest from continued disagreement after a retest.
    def allocations(indices):
        conflicts = [i for i in indices if trace["first"][i] == "x"]
        return dict(first_conflicts=len(conflicts), conflicts_retested=sum(i in second for i in conflicts),
                    retested=sum(i in second for i in indices))
    return dict(reasons=reasons, patterns=[dict(first=a, second=b, count=n) for (a,b),n in patterns.items()],
                archive_allocation=allocations(range(len(cold))), photo_allocation=allocations(slots), rows=rows)


def audit(root):
    previous = pinned(root/"score.json", SCORE_HASH)
    photos = pinned(PRIOR/"sources.json", SOURCE_PIN)
    logs = {}
    for batch, expected in RECEIPTS.items():
        folder = root/batch
        pinned(folder/"receipt.json", expected)
        logs[batch] = checked_logs(folder, folder)
    results = {}
    for batch, seed in SEEDS.items():
        world, senders, decisions = logs[batch]
        pub = previous["batches"][batch]
        slots, _ = layout(seed)
        by_world = {w: world_audit(world, senders[w], decisions, slots, photos[batch]["photos"], seed, w, pub)
                    for w in WORLDS}
        rows = [r for w in by_world.values() for r in w["rows"]]
        counts = {k: sum(v["reasons"][k] for v in by_world.values()) for k in REASONS}
        lost = {k: sum(r["reason"] == k and r["direct_outcome"] == "retrieved" for r in rows) for k in REASONS}
        for face in FACES:
            pose = pub["poses"][face]
            if (len(rows) != pose["arms"]["own"]["abstained"] or
                    sum(lost.values()) != pose["forgone_retrievals"]["unknown"]):
                raise ValueError("abstentions or forgone grasps differ from the published score")
        results[batch] = dict(total=len(rows), reasons=counts, forgone_retrievals=lost, worlds=by_world)
    return dict(seal="1003f397ccec93bc66f2d4127177460936e9e5e4", score_sha256=SCORE_HASH, batches=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    save(args.output, audit(args.root))
