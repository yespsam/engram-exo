"""Stage photos, send two pixel-only observations, then seal archive-only reach commands."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from engram.event_affect_reader import FILES
from tools.active_send import save
from tools.budget_stress import calibration
from tools.cup_locator import FRAME, directions
from tools.cup_locator_score import METHODS, MODEL_SHA, N, ROOT, SEEDS, TRAIN, layout, rank, read_sources, world_for
from tools.event_affect_experiment import transmit
from tools.paired_packet_demo import digest
from tools.photo_tabletop import ANNOTATION_SHA, ARCHIVE_SHA, BASE, eligible, fetch, mirrored, original, pixels
from tools.photo_tabletop_score import read_rosters
from tools.tabletop_retrieval import run_controller

FROZEN_MODEL = ROOT / "docs/cup-locator/model.json"


def photograph(cache, row):
    path = original(cache, row)
    frame = pixels(path, row["size"])
    return dict(row, jpeg_sha256=digest(path), gray_sha256=sha256(frame).hexdigest()), frame


def prepare(cache, output):
    if digest(FROZEN_MODEL) != MODEL_SHA:
        raise ValueError("unlocked model")
    old = {r["id"] for rows in read_rosters(TRAIN).values() for r in rows}
    archive = fetch(cache/"official.zip", BASE+"annotations/annotations_trainval2017.zip")
    if digest(archive) != ARCHIVE_SHA:
        raise ValueError("official archive differs")
    with ZipFile(archive) as z:
        raw = z.read("annotations/instances_train2017.json")
    if sha256(raw).hexdigest() != ANNOTATION_SHA:
        raise ValueError("official annotations differ")
    sides = [[r for r in side if r["id"] not in old] for side in eligible(json.loads(raw))]
    if [len(s) for s in sides] != [52, 111]:
        raise ValueError("fresh inventory differs")
    chosen = [sorted(s, key=lambda r: rank("roster", r["id"]))[:N] for s in sides]
    all_sources = {}
    with ThreadPoolExecutor(max_workers=8) as workers:
        for parity, batch in enumerate(SEEDS):
            rows = sorted(chosen[0][parity::2]+chosen[1][parity::2], key=lambda r: rank("order", r["id"]))
            records, frames = zip(*workers.map(lambda r: photograph(cache, r), rows))
            raw = b"".join(frames)
            all_sources[batch] = dict(photos=records, cameras={"A": sha256(raw).hexdigest(),
                                      "B": sha256(mirrored(raw)).hexdigest()})
    save(output/"sources.json", all_sources)
    save(output/"source-receipt.json", dict(sources_sha256=digest(output/"sources.json")))
    if (output/"model.json").resolve() != FROZEN_MODEL.resolve():
        copyfile(FROZEN_MODEL, output/"model.json")
    read_sources(output)


def old(method, seed, world, model, out, raw):
    if len(raw) != N * FRAME or digest(model) != MODEL_SHA:
        raise ValueError("invalid observer input or unpinned model")
    observed = directions(raw, model if method == "locator" else None)
    slots, sides = layout(seed)
    if world == "B":
        sides = list("".join(sides).translate(str.maketrans("LR", "RL")))
    for slot, bit in zip(slots, observed):
        sides[slot] = "LR"[bit]
    trace, _ = transmit(out/"cold", seed+40, [[int(side == "R") for side in sides]], calibration())
    trace["files"] = {n: digest(out/"cold"/n) for n in FILES}
    # The proof identifies both channel attempts without publishing waveform arrays.
    waves = trace.pop("first_wave_sha") + trace.pop("second_wave_sha")
    trace["wave_digest"] = sha256("".join(waves).encode("ascii")).hexdigest()
    save(out/"trace.json", trace)
    save(out/"report.json", dict(pixels=sha256(raw).hexdigest(), locations="".join(sides)))


def predict(batch, cache, ref, output):
    entry = read_sources(ref)[batch]
    seed = SEEDS[batch]
    frames = []
    for row in entry["photos"]:
        checked, frame = photograph(cache, row)
        if checked != row:
            raise ValueError("held-out source differs")
        frames.append(frame)
    raw = b"".join(frames)
    streams = {"A": raw, "B": mirrored(raw)}
    if {name: sha256(data).hexdigest() for name, data in streams.items()} != entry["cameras"]:
        raise ValueError("unsealed camera stream")
    for method in METHODS:
        target = output/method
        save(target/"world.json", world_for(entry, seed))
        senders, decisions = {}, []
        with TemporaryDirectory() as tmp:
            banks = Path(tmp)
            for name, data in streams.items():
                sender = banks/name
                subprocess.run([sys.executable, "-m", "tools.cup_locator_trial", "old", method, str(seed),
                                name, str(ref/"model.json"), str(sender)], input=data, check=True)
                senders[name] = {n: json.loads((sender/(n+".json")).read_bytes()) for n in ("report", "trace")}
            for name, other in (("A", "B"), ("B", "A")):
                for face in ("near", "far"):
                    for arm, archive in (("own", banks/name/"cold"), ("swap", banks/other/"cold"), ("empty", None)):
                        decisions.append(dict(world=name, facing=face, arm=arm, **run_controller(archive, face)))
        save(target/"sender.json", senders)
        save(target/"decisions.json", decisions)
        save(target/"receipt.json", {n: digest(target/n) for n in ("world.json", "sender.json", "decisions.json")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="stage", required=True)
    prep = subs.add_parser("prepare")
    prep.add_argument("cache", type=Path)
    prep.add_argument("output", type=Path)
    run = subs.add_parser("predict")
    run.add_argument("batch", choices=SEEDS)
    for arg in ("cache", "ref", "output"):
        run.add_argument(arg, type=Path)
    observe = subs.add_parser("old")
    observe.add_argument("method", choices=METHODS)
    observe.add_argument("seed", type=int)
    observe.add_argument("world", choices=("A", "B"))
    observe.add_argument("model", type=Path)
    observe.add_argument("out", type=Path)
    args = cli.parse_args()
    if args.stage == "prepare":
        prepare(args.cache, args.output)
    elif args.stage == "predict":
        predict(args.batch, args.cache, args.ref, args.output)
    else:
        old(args.method, args.seed, args.world, args.model, args.out, sys.stdin.buffer.read())
