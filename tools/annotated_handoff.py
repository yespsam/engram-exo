"""Run the annotation-fed sender, close it and collect blind commands from the cold reader."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from engram.event_affect_reader import FILES
from engram.probe_reader import IDS
from tools.active_send import save
from tools.annotated_handoff_score import FLIP, WORLD_PINS, annotated_payload, references
from tools.budget_stress import calibration
from tools.cup_locator_score import SEEDS
from tools.event_affect_experiment import transmit
from tools.paired_packet_demo import digest
from tools.tabletop_retrieval import run_controller
from tools.tabletop_score import FACES, LOGS


def send(payload, seed, folder):
    if len(payload) != len(IDS) or set(payload) - set("LR"):
        raise ValueError("sender requires one left/right input for every channel slot")
    bits = [int(side == "R") for side in payload]
    trace, _ = transmit(folder/"cold", seed+40, [bits], calibration())
    waves = trace.pop("first_wave_sha") + trace.pop("second_wave_sha")
    save(folder/"sender.json", dict(input_sides=payload, trace=trace,
         wave_sha256=sha256("".join(waves).encode("ascii")).hexdigest(),
         files={n: digest(folder/"cold"/n) for n in FILES}))


def predict(batch, output):
    seed = SEEDS[batch]
    entry, world = references(batch)
    original = annotated_payload(entry, seed)
    save(output/"world.json", world)
    if digest(output/"world.json") != WORLD_PINS[batch]:
        raise ValueError("scene serialization differs from frozen placement log")
    senders, decisions = {}, []
    with TemporaryDirectory() as tmp:
        banks = Path(tmp)
        for name, payload in (("A", original), ("B", original.translate(FLIP))):
            dest = banks/name
            subprocess.run([sys.executable, "-m", "tools.annotated_handoff", "send", str(seed), str(dest)],
                           input=payload.encode("ascii"), check=True)
            senders[name] = json.loads((dest/"sender.json").read_bytes())
        for name, other in (("A", "B"), ("B", "A")):
            for pose in FACES:
                for arm, source in (("own", banks/name/"cold"), ("swap", banks/other/"cold"), ("empty", None)):
                    decisions.append(dict(world=name, facing=pose, arm=arm, **run_controller(source, pose)))
    save(output/"sender.json", senders)
    save(output/"decisions.json", decisions)
    save(output/"receipt.json", {n: digest(output/n) for n in LOGS})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cmd = cli.add_subparsers(dest="stage", required=True)
    old = cmd.add_parser("send")
    old.add_argument("seed", type=int)
    old.add_argument("folder", type=Path)
    trial = cmd.add_parser("predict")
    trial.add_argument("batch", choices=SEEDS)
    trial.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.stage == "send":
        send(sys.stdin.buffer.read().decode("ascii"), args.seed, args.folder)
    else:
        predict(args.batch, args.output)
