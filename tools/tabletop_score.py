"""Open hashed tabletop records and independently apply the contact rule to sealed commands."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from engram.cartridge import atomic_write
from engram.event_affect_reader import FILES, STAMP, ledger, witness
from engram.packet_bank import program_archive, read_archive
from engram.probe_reader import IDS
from tools.event_affect_design import merged

SEEDS = {"initial": 69101, "replication": 69201}
LOGS = ("world.json", "sender.json", "decisions.json")
ARMS = ("own", "swap", "empty")
FACES = ("near", "far")


def outcome(x, drift, facing, command):
    if command == "?":
        return "abstained"
    # Convert body-relative movement to the fixed table axis before checking contact.
    target_right = (command == "R") if facing == "near" else (command == "L")
    centre = 35 if target_right else 12
    if target_right != (x >= 24):
        return "wrong_tray"
    return "retrieved" if abs(centre + drift - x) <= 4 else "missed_grip"


def checked_logs(folder, pins):
    raw = {name: (folder/name).read_bytes() for name in LOGS}
    measured = {name: sha256(content).hexdigest() for name, content in raw.items()}
    for receipt in (folder/"receipt.json", pins/"receipt.json"):
        if json.loads(receipt.read_bytes()) != measured:
            raise ValueError("tabletop log hash differs from receipt")
    return [json.loads(raw[n]) for n in LOGS]


def batch_score(folder, pins, seed):
    world, senders, decisions = checked_logs(folder, pins)
    places = world["placements"]
    n = len(IDS)
    if (set(places) != {"A", "B"} or set(senders) != set(places) or set(world["cameras"]) != set(places)
            or any(len(p) != n for p in places.values()) or sum(x < 24 for x, _ in places["A"]) != n//2
            or any(b != [47-x, -d] or min(abs(x-12), abs(x-35)) > 4 or abs(d) > 2
                   for (x,d), b in zip(places["A"], places["B"]))):
        raise ValueError("unexpected paired world roster or geometry")
    codes, images = {}, {}
    upstream = dict(sensor_wrong=0, channel_reversed=0, channel_unknown=0, recorded=2*n)
    for name, source in senders.items():
        report, trace = source["report"], source["trace"]
        old = report["locations"]
        if report["pixels"] != world["cameras"][name] or len(old) != n or set(old) - set("LR"):
            raise ValueError("old observer input or report differs")
        codes[name] = merged(trace, seed + 40)
        image = program_archive(witness(), ledger(codes[name]), created_at=STAMP)
        _, packets, manifest = read_archive(image)
        hashes = {k: sha256(v).hexdigest() for k,v in zip(FILES, (image, packets, manifest))}
        if hashes != trace["files"]:
            raise ValueError("sealed contents do not reconstruct the transmitted archive")
        images[name] = hashes["archive.nor"]
        for (x, _), remembered, sent in zip(places[name], old, codes[name]):
            upstream["sensor_wrong"] += (x >= 24) != (remembered == "R")
            upstream["channel_reversed"] += sent != "?" and sent != remembered
            upstream["channel_unknown"] += sent == "?"
    by_id = {(r["world"],r["facing"],r["arm"]): r for r in decisions}
    roster = {(w,f,a) for w in places for f in FACES for a in ARMS}
    if len(decisions) != len(roster) or set(by_id) != roster:
        raise ValueError("missing, duplicate or extra delivery")
    result = {}
    for facing in FACES:
        outcomes = {arm: [] for arm in (*ARMS, "oracle")}
        mismatches = {"own": 0, "swap": 0, "empty": 0}
        for name, other in (("A","B"), ("B","A")):
            for arm, donor in (("own",name), ("swap",other), ("empty",None)):
                row = by_id[name,facing,arm]
                commands = row["commands"]
                if row["image"] != images.get(donor) or len(commands) != n or set(commands) - set("LR?"):
                    raise ValueError("unexpected archive delivery or motor commands")
                for i, ((x, drift), command) in enumerate(zip(places[name], commands)):
                    if donor is None:
                        correct_command = "L"
                    else:
                        slot = codes[donor][i]
                        correct_command = slot if facing == "near" else {"L":"R","R":"L","?":"?"}[slot]
                    mismatches[arm] += command != correct_command
                    outcomes[arm].append(outcome(x, drift, facing, command))
            for x, drift in places[name]:
                # Mechanical ceiling knows the occupied tray but not where within it to aim.
                centre = 12 if x < 24 else 35
                outcomes["oracle"].append("retrieved" if abs(x - (centre + drift)) <= 4 else "missed_grip")
        counts = {arm: {k: rows.count(k) for k in ("retrieved","wrong_tray","missed_grip","abstained")}
                  for arm, rows in outcomes.items()}
        total = 2*n
        own = counts["own"]
        paired = {}
        for control in ("empty","swap"):
            pairs = list(zip(outcomes["own"],outcomes[control]))
            gained = sum(a == "retrieved" and b != "retrieved" for a,b in pairs)
            lost = sum(a != "retrieved" and b == "retrieved" for a,b in pairs)
            paired[control] = dict(gained=gained, lost=lost, net=gained-lost)
        attempts = total-own["abstained"]
        gates = dict(net_gain=all(10*p["net"] >= total for p in paired.values()),
                     wrong_tray=attempts > 0 and 100*own["wrong_tray"] <= 15*attempts,
                     mapping=not any(mismatches.values()))
        result[facing] = dict(opportunities=total, counts=counts, paired=paired, mapping_errors=mismatches,
                              gates=gates, passed=all(gates.values()))
    return dict(upstream=upstream, by_pose=result, passed=all(v["passed"] for v in result.values()))


def score(root, pins):
    batches = {b: batch_score(root/b, pins/b, seed) for b,seed in SEEDS.items()}
    return dict(batches=batches, passed=all(b["passed"] for b in batches.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("root","receipts","output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    result = score(args.root, args.receipts)
    atomic_write(args.output, (json.dumps(result, indent=2) + "\n").encode())
