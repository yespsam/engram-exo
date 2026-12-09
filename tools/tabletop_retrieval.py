"""Render the paired worlds, exit the old process, then seal archive-only motor commands."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

from engram.event_affect_reader import FILES
from engram.probe_reader import IDS, allocation
from tools.active_send import save
from tools.budget_stress import calibration
from tools.event_affect_design import merged
from tools.event_affect_experiment import observe, publish_bank
from tools.paired_packet_demo import digest

BATCHES = {"initial": 69101, "replication": 69201}
WIDTH, HEIGHT = 48, 16
ROOT = Path(__file__).resolve().parents[1]


def world(seed):
    placement, glare, noise, motor = [Random(f"tabletop-v1/{tag}/{seed}")
                                      for tag in ("placement", "glare", "pixels", "motor")]
    sides = [0, 1] * (len(IDS) // 2)
    placement.shuffle(sides)
    frames = {"A": bytearray(), "B": bytearray()}
    truth = {"A": [], "B": []}
    for side in sides:
        x = (12, 35)[side] + placement.randint(-4, 4)
        drift = motor.randint(-2, 2)
        frame = bytearray(noise.randrange(12, 45) for _ in range(WIDTH * HEIGHT))
        marks = [(x, 8, 195)]
        if glare.randrange(8) == 0:
            marks.append((glare.choice((12, 35)), 4, 235))
        for cx, cy, value in marks:
            for y in range(cy - 1, cy + 2):
                start = y * WIDTH + cx - 1
                frame[start:start + 3] = bytes([value]) * 3
        frames["A"].extend(frame)
        for start in range(0, len(frame), WIDTH):
            frames["B"].extend(frame[start:start + WIDTH][::-1])
        truth["A"].append([x, drift])
        truth["B"].append([WIDTH - 1 - x, -drift])
    return frames, truth


def remember(raw):
    size = WIDTH * HEIGHT
    if len(raw) != len(IDS) * size:
        raise ValueError("wrong camera stream length")
    observation = []
    for start in range(0, len(raw), size):
        frame = raw[start:start + size]
        peak = max(frame)
        xs = [i % WIDTH for i, value in enumerate(frame) if value == peak]
        observation.append(int(2 * sum(xs) >= WIDTH * len(xs)))
    return observation


def old_instance(folder, noise_seed, raw):
    bits = remember(raw)
    save(folder / "report.json", dict(pixels=sha256(raw).hexdigest(), locations="".join("LR"[b] for b in bits)))
    cal = calibration()
    first, fw = observe(cal, bits, noise_seed, range(len(bits)), 1)
    chosen = allocation(first, str(noise_seed), "A", None)[2]
    second, sw = observe(cal, bits, noise_seed, chosen, 2)
    trace = dict(first=first, selected=chosen, second=second)
    codes = merged(trace, noise_seed)
    publish_bank(folder / "cold", codes)
    save(folder / "trace.json", dict(**trace, wave_digest=sha256("".join(fw + sw).encode("ascii")).hexdigest(),
                                    files={n: digest(folder / "cold" / n) for n in FILES}))


def run_controller(source, facing):
    with TemporaryDirectory() as tmp:
        args = ["--empty"]
        if source is not None:
            bare = Path(tmp) / "archive"
            bare.mkdir()
            for name in FILES:
                copyfile(source / name, bare / name)
            args = ["--archive", "archive"]
        launch = ("import sys,runpy;sys.path.insert(0,sys.argv.pop(1));"
                  "runpy.run_module('engram.tabletop_controller',run_name='__main__')")
        proc = subprocess.run([sys.executable, "-I", "-c", launch, str(ROOT), facing, *args],
                              cwd=tmp, check=True, capture_output=True)
        return json.loads(proc.stdout)


def predict(batch, out):
    seed = BATCHES[batch]
    frames, positions = world(seed)
    save(out / "world.json", dict(placements=positions, cameras={k: sha256(v).hexdigest() for k,v in frames.items()}))
    reports, decisions = {}, []
    with TemporaryDirectory() as tmp:
        banks = Path(tmp)
        for name, raw in frames.items():
            folder = banks / name
            subprocess.run([sys.executable, "-m", "tools.tabletop_retrieval", "old", str(seed + 40), str(folder)],
                           input=bytes(raw), check=True)
            reports[name] = {key: json.loads((folder / (key + ".json")).read_bytes()) for key in ("report", "trace")}
        for name, other in (("A", "B"), ("B", "A")):
            for facing in ("near", "far"):
                for arm, bank in (("own", banks/name/"cold"), ("swap", banks/other/"cold"), ("empty", None)):
                    decisions.append(dict(world=name, facing=facing, arm=arm, **run_controller(bank, facing)))
    save(out / "sender.json", reports)
    save(out / "decisions.json", decisions)
    save(out / "receipt.json", {n: digest(out/n) for n in ("world.json", "sender.json", "decisions.json")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="stage", required=True)
    old = sub.add_parser("old")
    old.add_argument("noise_seed", type=int)
    old.add_argument("folder", type=Path)
    batch = sub.add_parser("predict")
    batch.add_argument("batch", choices=BATCHES)
    batch.add_argument("folder", type=Path)
    args = cli.parse_args()
    if args.stage == "old":
        old_instance(args.folder, args.noise_seed, sys.stdin.buffer.read())
    else:
        predict(args.batch, args.folder)
