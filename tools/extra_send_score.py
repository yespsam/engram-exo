"""Score one blind extra read per previously unknown photo slot against sealed scene data."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from engram.event_affect_reader import FILES, STAMP, ledger, witness
from engram.paired_packets import readout
from engram.packet_bank import program_archive, read_archive
from tools.active_send import save
from tools.annotated_handoff_score import OUTCOMES, WORLDS, body_command, cold_state
from tools.annotated_unknowns import RECEIPTS, REASONS, SCORE_HASH, pinned
from tools.cup_locator_score import ROOT, SEEDS, layout
from tools.tabletop_score import FACES, checked_logs, outcome

PRIOR = ROOT/"docs/annotated-handoff"
AUDIT_HASH = "44329af2b5589701857619f71509ffb84fbc36776a0d96ae13ff36491b7248a9"


def old_logs(batch):
    folder = PRIOR/batch
    pinned(folder/"receipt.json", RECEIPTS[batch])
    return checked_logs(folder, folder)


def original_commands(decisions, name):
    return next(r["commands"] for r in decisions
                if (r["world"], r["arm"], r["facing"]) == (name, "own", "near"))


def fill_unknowns(original, indices, rows):
    if [r["slot"] for r in rows] != indices or any(original[i] != "?" for i in indices):
        raise ValueError("extra attempts differ from selected unknowns")
    updated = list(original)
    for r in rows:
        if not re.fullmatch("[0-9a-f]{64}", r["signal_sha256"]):
            raise ValueError("missing signal digest")
        label, _ = readout(r["reading"], "agreement")
        updated[r["slot"]] = {"left": "L", "right": "R", "unknown": "?"}[label]
    return "".join(updated)


def check_cold(record, updated):
    image = program_archive(witness(), ledger(updated), created_at=STAMP)
    _, packets, manifest = read_archive(image)
    hashes = {n: sha256(raw).hexdigest() for n, raw in zip(FILES, (image, packets, manifest))}
    if record["files"] != hashes or set(record["actions"]) != set(FACES):
        raise ValueError("extra read cold archive or pose roster differs")
    for face, action in record["actions"].items():
        if action != dict(image=hashes["archive.nor"], commands=body_command(updated, face)):
            raise ValueError("cold command differs from decoded direction")


def counts(rows, key, categories):
    return {v: sum(r[key] == v for r in rows) for v in categories}


def summarize(rows):
    return dict(attempts=len(rows), directions=counts(rows, "direction", ("correct", "reversed", "unknown")),
                actions={face: counts(rows, face, OUTCOMES) for face in FACES})


def score_batch(batch, blind, audit, baseline):
    if set(blind) != set(WORLDS):
        raise ValueError("invalid blind world roster")
    world, _, decisions = old_logs(batch)
    slots, _ = layout(SEEDS[batch])
    rows = []
    for name, record in blind.items():
        original = original_commands(decisions, name)
        targets = [i for i in slots if original[i] == "?"]
        audited = audit["worlds"][name]["rows"]
        if [r["slot"] for r in audited] != targets:
            raise ValueError("public unknown list differs from sealed actions")
        updated = fill_unknowns(original, targets, record["attempts"])
        check_cold(record, updated)
        for prev, extra in zip(audited, record["attempts"]):
            i = prev["slot"]
            x, drift = world["placements"][name][i]
            truth = "LR"[x >= 24]
            if truth != prev["input_side"]:
                raise ValueError("audit and placement disagree")
            row = dict(world=name, slot=i, photo_id=prev["photo_id"], original_reason=prev["reason"],
                       sent=truth, read=updated[i], direction=cold_state(updated[i], truth))
            for face in FACES:
                row[face] = outcome(x, drift, face, record["actions"][face]["commands"][i])
            rows.append(row)
    if len(rows) != audit["total"]:
        raise ValueError("extra cost differs from the frozen roster")
    result = summarize(rows)
    totals = {}
    for face in FACES:
        old = baseline["poses"][face]["arms"]["own"]
        if old["abstained"] != len(rows):
            raise ValueError("original abstentions differ from intervention set")
        new = {k: old[k] + result["actions"][face][k] for k in OUTCOMES}
        new["abstained"] -= len(rows)
        reaches = sum(new.values()) - new["abstained"]
        totals[face] = dict(original=old, with_extra=new, reaches=reaches,
                            within_original_wrong_tray_limit=reaches > 0 and 100*new["wrong_tray"] <= 15*reaches)
    return dict(**result, by_original_reason={reason: summarize([r for r in rows if r["original_reason"] == reason])
                for reason in REASONS}, all_photo_slots=totals, rows=rows)


def score(root, refs):
    audit = pinned(PRIOR/"unknowns.json", AUDIT_HASH)["batches"]
    baseline = pinned(PRIOR/"score.json", SCORE_HASH)["batches"]
    results = {}
    for batch in SEEDS:
        receipt = json.loads((refs/batch/"receipt.json").read_bytes())
        if (receipt != json.loads((root/batch/"receipt.json").read_bytes()) or
                receipt["old_receipt_sha256"] != RECEIPTS[batch] or receipt["unknowns_sha256"] != AUDIT_HASH or
                receipt["old_score_sha256"] != SCORE_HASH):
            raise ValueError("extra send receipt or independent references differ")
        blind = pinned(root/batch/"blind.json", receipt["blind_sha256"])
        results[batch] = score_batch(batch, blind, audit[batch], baseline[batch])
    return dict(batches=results)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("root", "refs", "output"):
        cli.add_argument(key, type=Path)
    args = cli.parse_args()
    save(args.output, score(args.root, args.refs))
