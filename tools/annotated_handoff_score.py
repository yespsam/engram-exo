"""Verify the correct-side sender's sealed inputs, archives and cold commands before scoring."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from engram.event_affect_reader import FILES, STAMP, ledger, witness
from engram.packet_bank import program_archive, read_archive
from engram.probe_reader import IDS, STATUS
from tools.active_send import save
from tools.cup_locator_score import ROOT, SEEDS, layout, read_sources, world_for
from tools.event_affect_design import merged
from tools.paired_packet_demo import digest
from tools.tabletop_score import ARMS, FACES, checked_logs, outcome

PRIOR = ROOT / "docs/cup-locator"
SOURCE_PIN = "638d686cfcc8b9153b82c1037a72bed1c28123966b7263655c6e6f7ffd695597"
SCORE_PIN = "685afd4ffbca42f0f51c33026c8fade0b038cf480b3ee5b7c5868663d488bb8e"
WORLD_PINS = {"initial": "63a75510ca5652f21102e4433af231741becb2d0ceae63cdb29c666a53127e3e",
              "replication": "96286249a580b6592886a55af66b63e536424336f583d4897a2a8fbab86f78e2"}
WORLDS = ("A", "B")
COLD = ("correct", "reversed", "unknown")
OUTCOMES = ("retrieved", "wrong_tray", "missed_grip", "abstained")
FLIP = str.maketrans("LR", "RL")


def references(batch):
    if digest(PRIOR/"sources.json") != SOURCE_PIN:
        raise ValueError("original photo roster differs")
    entry = read_sources(PRIOR)[batch]
    path = PRIOR/batch/"locator/world.json"
    if digest(path) != WORLD_PINS[batch]:
        raise ValueError("original placement or drift log differs")
    world = json.loads(path.read_bytes())
    if world != world_for(entry, SEEDS[batch]):
        raise ValueError("original scene does not match the photo roster")
    return entry, world


def annotated_payload(entry, seed):
    slots, payload = layout(seed)
    if len(slots) != len(entry["photos"]):
        raise ValueError("annotation/slot count differs")
    for i, r in zip(slots, entry["photos"]):
        x, _, width, _ = r["box"]
        payload[i] = "R" if 2*x+width >= r["size"][0] else "L"
    return "".join(payload)


def cold_archive(sender, expected, seed):
    if sender["input_sides"] != expected:
        raise ValueError("sender did not receive the correct side in every slot")
    trace = sender["trace"]
    if (len(trace["first"]) != len(IDS) or len(trace["selected"]) != 64
            or set(trace["first"]) - set(STATUS)):
        raise ValueError("unexpected first readings or retest budget")
    codes = merged(trace, seed+40)
    image = program_archive(witness(), ledger(codes), created_at=STAMP)
    _, packets, manifest = read_archive(image)
    hashes = {n: sha256(raw).hexdigest() for n, raw in zip(FILES, (image, packets, manifest))}
    if hashes != sender["files"]:
        raise ValueError("cold file hash differs from reconstructed archive")
    return codes, hashes["archive.nor"]


def body_command(side, face):
    return side.translate(FLIP) if face == "far" else side


def cold_state(side, truth):
    if side == "?":
        return "unknown"
    return "correct" if side == truth else "reversed"


def assess_gates(arms, n, mapping_errors, unknown_actions):
    own = arms["own"]
    attempts = n-own["abstained"]
    gains = {arm: own["retrieved"]-arms[arm]["retrieved"] for arm in ("empty", "swap")}
    return gains, dict(control_gain=all(10*g >= n for g in gains.values()),
                       wrong_tray=attempts > 0 and 100*own["wrong_tray"] <= 15*attempts,
                       mapping=mapping_errors == 0, unknown_abstention=unknown_actions == 0)


def score_batch(batch, folder, pins, previous):
    seed = SEEDS[batch]
    entry, independent_world = references(batch)
    world, senders, decisions = checked_logs(folder, pins)
    if world != independent_world or digest(folder/"world.json") != WORLD_PINS[batch]:
        raise ValueError("sealed scene differs from independent reference")
    if set(senders) != set(WORLDS):
        raise ValueError("missing or extra sender")
    slots, _ = layout(seed)
    sides, images = {}, {}
    for w in WORLDS:
        # Independent of the sender's box-to-side implementation.
        truth = "".join("LR"[x >= 24] for x, _ in world["placements"][w])
        sides[w], images[w] = cold_archive(senders[w], truth, seed)

    commands = {}
    for row in decisions:
        key = (row["world"], row["facing"], row["arm"])
        if key in commands or len(row["commands"]) != len(IDS) or set(row["commands"]) - set("LR?"):
            raise ValueError("duplicate delivery or invalid command vector")
        commands[key] = row
    roster = {(w, face, arm) for w in WORLDS for face in FACES for arm in ARMS}
    if set(commands) != roster:
        raise ValueError("missing or extra cold delivery")

    by_world = {}
    for w in WORLDS:
        counts = Counter(cold_state(sides[w][i], senders[w]["input_sides"][i]) for i in slots)
        by_world[w] = {s: counts[s] for s in COLD}
    poses = {}
    n = len(slots)*len(WORLDS)
    for face in FACES:
        arms = {arm: dict.fromkeys(OUTCOMES, 0) for arm in ARMS}
        cross = {state: dict.fromkeys(OUTCOMES, 0) for state in COLD}
        direct = dict.fromkeys(OUTCOMES, 0)
        forgone = dict.fromkeys(COLD, 0)
        mapping_errors = unknown_actions = 0
        for w, other in (("A", "B"), ("B", "A")):
            positions = world["placements"][w]
            for arm, donor in (("own", w), ("swap", other), ("empty", None)):
                row = commands[w, face, arm]
                if row["image"] != images.get(donor):
                    raise ValueError("controller was offered a different archive")
                expected = body_command(sides[donor], face) if donor else "L"*len(IDS)
                actions = row["commands"]
                mapping_errors += sum(a != e for a, e in zip(actions, expected))
                unknown_actions += sum(e == "?" and a != "?" for a, e in zip(actions, expected))
                for i in slots:
                    x, drift = positions[i]
                    actual = outcome(x, drift, face, actions[i])
                    arms[arm][actual] += 1
                    if arm == "own":
                        truth = "LR"[x >= 24]
                        state = cold_state(sides[w][i], truth)
                        cross[state][actual] += 1
                        ideal = outcome(x, drift, face, body_command(truth, face))
                        direct[ideal] += 1
                        if ideal == "retrieved" and actual != "retrieved":
                            forgone[state] += 1
        gains, gates = assess_gates(arms, n, mapping_errors, unknown_actions)
        old = previous["poses"][face]["counts"]
        poses[face] = dict(opportunities=n, arms=arms, cold_vs_action=cross, direct_correct_side=direct,
                           forgone_retrievals=forgone, control_gain_counts=gains, mapping_errors=mapping_errors,
                           unknown_actions=unknown_actions, gates=gates,
                           previous_own_retrieved={m: a["own"]["retrieved"] for m, a in old.items()})
    return dict(cold_by_world=by_world, poses=poses, passed=all(all(p["gates"].values()) for p in poses.values()))


def score(root, pins):
    if digest(PRIOR/"score.json") != SCORE_PIN:
        raise ValueError("previous score differs from protocol")
    previous = json.loads((PRIOR/"score.json").read_bytes())["batches"]
    batches = {b: score_batch(b, root/b, pins/b, previous[b]) for b in SEEDS}
    return dict(batches=batches, passed=all(row["passed"] for row in batches.values()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "pins", "output"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    save(args.output, score(args.root, args.pins))
