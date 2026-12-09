"""Open sealed paired decisions, verify their archives, and score only held-out photo slots."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random

from engram.probe_reader import IDS
from tools.active_send import save
from tools.paired_packet_demo import digest
from tools.photo_tabletop_score import read_rosters
from tools.tabletop_score import ARMS, FACES, batch_score, checked_logs, outcome

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "docs/photo-tabletop"
MODEL_SHA = "0d670cb98f5a0d33e7a1fd5a26401eabdfb69e9d2f56043aea7c6c158808d7bc"
SEEDS = {"initial": 73101, "replication": 73201}
METHODS = ("brightness", "locator")
N = 52


def rank(tag, image_id):
    return sha256(f"cup-locator/v1/{tag}/{image_id}".encode("ascii")).digest()


def read_sources(ref):
    if digest(ref/"model.json") != MODEL_SHA or digest(ref/"sources.json") != json.loads(
            (ref/"source-receipt.json").read_bytes())["sources_sha256"]:
        raise ValueError("locator or photo source hash differs")
    old = read_rosters(TRAIN)
    train_pins = json.loads((ref/"model.json").read_bytes())["training"]
    if train_pins != {name: digest(TRAIN/name/"sources.jsonl") for name in old}:
        raise ValueError("training roster differs from frozen weights")
    sources = json.loads((ref/"sources.json").read_bytes())
    if set(sources) != set(SEEDS):
        raise ValueError("unexpected batches")
    all_rows = [r for rows in old.values() for r in rows]
    for entry in sources.values():
        rows = entry["photos"]
        if len(rows) != N or sum(r["x"] < 24 for r in rows) != N//2:
            raise ValueError("invalid held-out balance")
        if rows != sorted(rows, key=lambda r: rank("order", r["id"])):
            raise ValueError("photo order differs")
        for r in rows:
            x, _, width, _ = r["box"]
            if int(48*(x+width/2)/r["size"][0]) != r["x"] or min(abs(r["x"]-12), abs(r["x"]-35)) > 4:
                raise ValueError("target differs from independent cup annotation")
        all_rows.extend(rows)
    keys = (lambda r: r["id"], lambda r: r["flickr"].rsplit("/", 1)[-1].split("_")[0],
            lambda r: r["jpeg_sha256"], lambda r: r["gray_sha256"])
    if any(len({k(r) for r in all_rows}) != len(all_rows) for k in keys):
        raise ValueError("training/test or cross-batch source overlap")
    return sources


def layout(seed):
    rng = Random(f"cup-locator/v1/slots/{seed}")
    slots = sorted(rng.sample(range(len(IDS)), N))
    filler = list("LR" * ((len(IDS)-N)//2))
    rng.shuffle(filler)
    it = iter(filler)
    return slots, ["." if i in slots else next(it) for i in range(len(IDS))]


def world_for(entry, seed):
    slots, background = layout(seed)
    rng = Random(f"cup-locator/v1/motor/{seed}")
    xs = [12 if side == "L" else 35 for side in background]
    for slot, record in zip(slots, entry["photos"]):
        xs[slot] = record["x"]
    pos = [[x, rng.randint(-2, 2)] for x in xs]
    return dict(placements={"A": pos, "B": [[47-x, -d] for x, d in pos]}, cameras=entry["cameras"])


def paired(old, new):
    if len(old) != len(new):
        raise ValueError("unpaired scores")
    gained = sum(b and not a for a, b in zip(old, new))
    lost = sum(a and not b for a, b in zip(old, new))
    return dict(n=len(old), brightness=sum(old), locator=sum(new), gained=gained, lost=lost, net=gained-lost)


def read_method(root, ref, entry, seed):
    world, senders, decisions = checked_logs(root, ref)
    if world != world_for(entry, seed):
        raise ValueError("sealed world differs from photographs or motor schedule")
    # Reuse the full-size scorer's validation of the 192+64 budget, all
    # archives, swapped deliveries, command roster and physical mappings.
    full = batch_score(root, ref, seed)
    slots, background = layout(seed)
    recognition, provenance = {}, {}
    actions = {pose: {arm: [] for arm in ARMS} for pose in FACES}
    for name in ("A", "B"):
        side = senders[name]["report"]["locations"]
        codes = next(r["commands"] for r in decisions if (r["world"], r["facing"], r["arm"]) == (name, "near", "own"))
        ballast = "".join(background)
        if name == "B":
            ballast = ballast.translate(str.maketrans("LR", "RL"))
        if any(c != "." and c != s for c, s in zip(ballast, side)):
            raise ValueError("unscored background payload differs")
        pos = world["placements"][name]
        truth = ["LR"[pos[i][0] >= 24] for i in slots]
        recognition[name] = [side[i] == t for i, t in zip(slots, truth)]
        provenance[name] = dict(
            old_wrong_preserved=sum(codes[i] == side[i] != t for i, t in zip(slots, truth)),
            correct_reversed=sum(side[i] == t and codes[i] not in (t, "?") for i, t in zip(slots, truth)),
            unknown=sum(codes[i] == "?" for i in slots))
        for row in decisions:
            if row["world"] == name:
                facing = row["facing"]
                actions[facing][row["arm"]].extend(
                    outcome(*pos[i], facing, row["commands"][i]) for i in slots)
    mapping = {face: full["by_pose"][face]["gates"]["mapping"] for face in FACES}
    return recognition, actions, mapping, provenance


def score(root, ref):
    result = {}
    for batch, entry in read_sources(ref).items():
        obs, acts, maps, attribution = {}, {}, {}, {}
        for m in METHODS:
            obs[m], acts[m], maps[m], attribution[m] = read_method(
                root/batch/m, ref/batch/m, entry, SEEDS[batch])
        perception = {w: paired(obs["brightness"][w], obs["locator"][w]) for w in ("A", "B")}
        poses = {}
        for face in FACES:
            counts = {}
            for m in METHODS:
                counts[m] = {arm: {status: a.count(status) for status in
                                   ("retrieved", "wrong_tray", "missed_grip", "abstained")}
                             for arm, a in acts[m][face].items()}
            def hits(method, arm):
                return [s == "retrieved" for s in acts[method][face][arm]]
            own = hits("locator", "own")
            direct = paired(hits("brightness", "own"), own)
            gains = {c: sum(own)-sum(hits("locator", c)) for c in ("empty", "swap")}
            attempts = len(own)-counts["locator"]["own"]["abstained"]
            gates = dict(more_retrieved=direct["net"] > 0,
                         control_gain=all(10*v >= len(own) for v in gains.values()),
                         wrong_tray=attempts > 0 and 100*counts["locator"]["own"]["wrong_tray"] <= 15*attempts,
                         mapping=all(maps[m][face] for m in METHODS))
            poses[face] = dict(counts=counts, paired_own=direct, control_gains=gains, gates=gates)
        passed = perception["A"]["net"] > 0 and all(all(p["gates"].values()) for p in poses.values())
        result[batch] = dict(perception=perception, poses=poses, wrong_tray_sources=attribution, passed=passed)
    return dict(batches=result, passed=all(b["passed"] for b in result.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "ref", "output"):
        cli.add_argument(arg, type=Path)
    args = cli.parse_args()
    save(args.output, score(args.root, args.ref))
