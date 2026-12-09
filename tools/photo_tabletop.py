"""Pin annotated COCO tabletop images, then send only their grayscale pixels to the old observer."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
from urllib.request import urlopen
from zipfile import ZipFile

import PIL
from PIL import Image

from engram.cartridge import atomic_write
from tools.active_send import save
from tools.ownership_design import write_rows
from tools.paired_packet_demo import digest
from tools.photo_tabletop_score import BATCHES, read_rosters
from tools.tabletop_retrieval import HEIGHT, WIDTH, run_controller

BASE = "https://s3.amazonaws.com/images.cocodataset.org/"
ARCHIVE_SHA = "113a836d90195ee1f884e704da6304dfaaecff1f023f49b6ca93c4aaae470268"
ANNOTATION_SHA = "610fce4944abdeb15354cc765333805529359d12d88f2f711393ca586901d01d"


def contains(x, y, polygon):
    vertices = list(zip(polygon[::2], polygon[1::2]))
    crossings = sum((ay > y) != (by > y) and x < ax + (bx-ax)*(y-ay)/(by-ay)
                    for (ax,ay),(bx,by) in zip(vertices, vertices[1:] + vertices[:1]))
    return crossings % 2 == 1


def eligible(data):
    images = {im["id"]: im for im in data["images"]}
    cups, tables = {}, {}
    for ann in data["annotations"]:
        if ann["category_id"] == 47:
            cups.setdefault(ann["image_id"], []).append(ann)
        elif ann["category_id"] == 67 and not ann["iscrowd"]:
            tables.setdefault(ann["image_id"], []).append(ann)
    sides = [[], []]
    for ident, items in cups.items():
        if len(items) != 1 or items[0]["iscrowd"]:
            continue
        cup, im = items[0], images[ident]
        x, y, width, height = cup["bbox"]
        cx, bottom = x + width/2, y + height + 2
        grid = int(WIDTH * cx / im["width"])
        matches = [table["id"] for table in tables.get(ident, [])
                   if any(contains(cx, bottom, p) for p in table["segmentation"])]
        if matches and min(abs(grid-12), abs(grid-35)) <= 4:
            sides[int(grid >= 24)].append(dict(id=ident, size=[im["width"], im["height"]], x=grid,
                                               cup=cup["id"], box=cup["bbox"], table=min(matches),
                                               license=im["license"], flickr=im["flickr_url"]))
    return sides


def fetch(path, url):
    if not path.is_file():
        for attempt in range(4):
            try:
                with urlopen(url, timeout=45) as res:
                    atomic_write(path, res.read())
                break
            except OSError:
                if attempt == 3:
                    raise
                sleep(2**attempt)
    return path


def pixels(path, size):
    if PIL.__version__ != "11.3.0":
        raise ValueError("use the locked Pillow version 11.3.0")
    with Image.open(path) as image:
        if image.format != "JPEG" or list(image.size) != size:
            raise ValueError("COCO image format or dimensions differ")
        return image.convert("L").resize((WIDTH, HEIGHT), Image.Resampling.BOX).tobytes()


def original(cache, row):
    name = f'{row["id"]:012}.jpg'
    return fetch(cache / "train2017" / name, BASE + "train2017/" + name)


def rank(tag, row):
    return sha256(f"photo-{tag}/v1/{row['id']}".encode("ascii")).digest()


def mirrored(raw):
    return b"".join(raw[i:i+WIDTH][::-1] for i in range(0, len(raw), WIDTH))


def prepare(cache, out):
    zip_path = fetch(cache / "official.zip", BASE + "annotations/annotations_trainval2017.zip")
    if digest(zip_path) != ARCHIVE_SHA:
        raise ValueError("COCO archive hash differs")
    with ZipFile(zip_path) as archive:
        raw = archive.read("annotations/instances_train2017.json")
    if sha256(raw).hexdigest() != ANNOTATION_SHA:
        raise ValueError("COCO instance annotation hash differs")
    sides = eligible(json.loads(raw))
    if [len(side) for side in sides] != [244, 303]:
        raise ValueError("eligibility inventory differs")
    ordered = [sorted(side, key=lambda r: rank("roster", r))[:192] for side in sides]

    def fingerprint(row):
        path = original(cache, row)
        frame = pixels(path, row["size"])
        return dict(**row, jpeg_sha256=digest(path), gray_sha256=sha256(frame).hexdigest()), frame

    with ThreadPoolExecutor(max_workers=8) as workers:
        for parity, batch in enumerate(BATCHES):
            rows = sorted(ordered[0][parity::2] + ordered[1][parity::2], key=lambda r: rank("order", r))
            records, frames = zip(*workers.map(fingerprint, rows))
            src = out/batch/"sources.jsonl"
            write_rows(src, records)
            raw = b"".join(frames)
            save(out/batch/"source-receipt.json", dict(sources_sha256=digest(src),
                 cameras={"A": sha256(raw).hexdigest(), "B": sha256(mirrored(raw)).hexdigest()}))
    read_rosters(out)


def predict(batch, cache, rosters, out):
    rows = read_rosters(rosters)[batch]
    raw = bytearray()
    for row in rows:
        path = original(cache, row)
        frame = pixels(path, row["size"])
        if digest(path) != row["jpeg_sha256"] or sha256(frame).hexdigest() != row["gray_sha256"]:
            raise ValueError(f"source or pixels differ for COCO image {row['id']}")
        raw.extend(frame)
    mirror = mirrored(raw)
    streams = {"A": raw, "B": mirror}
    seed = BATCHES[batch]
    motor = Random(f"photo-motor/v1/{seed}")
    pose = [[r["x"], motor.randint(-2, 2)] for r in rows]
    save(out/"world.json", dict(placements={"A": pose, "B": [[47-x,-d] for x,d in pose]},
                                cameras={w: sha256(v).hexdigest() for w,v in streams.items()}))
    reports, decisions = {}, []
    with TemporaryDirectory() as tmp:
        banks = Path(tmp)
        for name, stream in streams.items():
            folder = banks/name
            subprocess.run([sys.executable,"-m","tools.tabletop_retrieval","old",str(seed+40),str(folder)],
                           input=bytes(stream), check=True)
            reports[name] = {k: json.loads((folder/(k+".json")).read_bytes()) for k in ("trace","report")}
        for name, other in (("A","B"),("B","A")):
            for face in ("near","far"):
                for arm, bank in (("own",banks/name/"cold"),("swap",banks/other/"cold"),("empty",None)):
                    decisions.append(dict(world=name, facing=face, arm=arm, **run_controller(bank,face)))
    save(out/"sender.json", reports)
    save(out/"decisions.json", decisions)
    save(out/"receipt.json", {n: digest(out/n) for n in ("world.json","sender.json","decisions.json")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="stage", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("cache", type=Path)
    p.add_argument("output", type=Path)
    run = sub.add_parser("predict")
    run.add_argument("batch", choices=BATCHES)
    for name in ("cache", "rosters", "output"):
        run.add_argument(name, type=Path)
    args = cli.parse_args()
    if args.stage == "prepare":
        prepare(args.cache, args.output)
    else:
        predict(args.batch, args.cache, args.rosters, args.output)
