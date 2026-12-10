"""Take one new wave per original unknown and pass a separate cold archive to the old controller."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from engram.event_affect_reader import FILES
from tools.active_send import save
from tools.annotated_handoff_score import WORLDS
from tools.annotated_unknowns import RECEIPTS, SCORE_HASH
from tools.budget_stress import calibration, signal
from tools.cup_locator_score import SEEDS, layout
from tools.event_affect_experiment import publish_bank
from tools.extra_send_score import AUDIT_HASH, fill_unknowns, old_logs, original_commands
from tools.paired_packet_demo import digest
from tools.retry_simulation import decode, signal_digest
from tools.tabletop_retrieval import run_controller
from tools.tabletop_score import FACES


def predict(batch, output):
    _, senders, decisions = old_logs(batch)
    seed = SEEDS[batch]
    slots, _ = layout(seed)
    cal = calibration()
    records = {}
    for name in WORLDS:
        original = original_commands(decisions, name)
        indices = [i for i in slots if original[i] == "?"]
        bits = [int(s == "R") for s in senders[name]["input_sides"]]
        waves = [signal(bits, seed+40, i, 3, "baseline", 0) for i in indices]
        readings = decode(cal, waves)
        rows = [dict(slot=i, signal_sha256=signal_digest(w), reading=r)
                for i, w, r in zip(indices, waves, readings)]
        updated = fill_unknowns(original, indices, rows)
        with TemporaryDirectory() as tmp:
            bank = Path(tmp)/"cold"
            publish_bank(bank, updated)
            files = {n: digest(bank/n) for n in FILES}
            actions = {face: run_controller(bank, face) for face in FACES}
        records[name] = dict(attempts=rows, files=files, actions=actions)
    save(output/"blind.json", records)
    save(output/"receipt.json", dict(blind_sha256=digest(output/"blind.json"),
         old_receipt_sha256=RECEIPTS[batch], unknowns_sha256=AUDIT_HASH, old_score_sha256=SCORE_HASH))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("batch", choices=SEEDS)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    predict(args.batch, args.output)
