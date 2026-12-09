"""Fit local cup/background appearance votes and infer sides from unlabelled frame bytes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

import numpy as np

from tools.active_send import save
from tools.paired_packet_demo import digest
from tools.photo_tabletop import original, pixels
from tools.photo_tabletop_score import read_rosters
from tools.tabletop_retrieval import HEIGHT, WIDTH, remember
from engram.probe_reader import IDS

SCALES = ((3, 2), (5, 3), (9, 5), (15, 8), (23, 12))
FRAME = WIDTH * HEIGHT
GROUPS, BITS = 64, 5


def comparisons():
    rng = Random(73100)
    pairs = []
    for _ in range(GROUPS * BITS):
        a, b = rng.sample(range(49), 2)
        pairs.append((a, b, rng.choice((-16, 0, 0, 0, 16))))
    return np.array(pairs).reshape(GROUPS, BITS, 3)


def window_indices(xs, ys, width, height):
    # Seven equidistant samples per axis, clamped at the frame boundary.
    def axis(centres, span, extent):
        offsets = np.rint(np.linspace(0, span-1, 7)).astype(int) - (span-1)//2
        return np.clip(np.asarray(centres)[:, None] + offsets, 0, extent-1)
    x, y = axis(xs, width, WIDTH), axis(ys, height, HEIGHT)
    return (y[:, :, None] * WIDTH + x[:, None, :]).reshape(-1, 49)


def leaves(patches, tests):
    a, b, threshold = tests.transpose(2, 0, 1)
    compared = patches[:, a] - patches[:, b] > threshold
    return np.sum(compared * (1 << np.arange(BITS)), axis=2)


def train(cache, old, output):
    rows = read_rosters(old)
    tests = comparisons()
    counts = np.zeros((2, GROUPS, 1 << BITS), dtype=int)
    for batch_rows in rows.values():
        for row in batch_rows:
            path = original(cache, row)
            raw = pixels(path, row["size"])
            if digest(path) != row["jpeg_sha256"] or sha256(raw).hexdigest() != row["gray_sha256"]:
                raise ValueError("training photograph differs from its pin")
            image = np.frombuffer(raw, dtype=np.uint8).astype(np.int16)
            x, y, w, h = row["box"]
            imw, imh = row["size"]
            cx, cy = row["x"], min(HEIGHT-1, int((y+h/2)*HEIGHT/imh))
            scale = min(SCALES, key=lambda s: (s[0]-w*WIDTH/imw)**2 + (s[1]-h*HEIGHT/imh)**2)
            for label, centre in enumerate((WIDTH-1-cx, cx)):
                patch = image[window_indices([centre], [cy], *scale)].reshape(7, 7)
                augmented = np.stack((patch.ravel(), patch[:, ::-1].ravel()))
                for leaf in leaves(augmented, tests):
                    counts[label, np.arange(GROUPS), leaf] += 1
    neg, pos = counts
    votes = np.rint(1000*(pos-neg)/(pos+neg+4)).astype(int)
    save(output, dict(training={b: digest(old/b/"sources.jsonl") for b in rows}, votes=votes.tolist()))


def directions(raw, model):
    if not raw or len(raw) % FRAME:
        raise ValueError("invalid camera frames")
    if model is None:
        if len(raw) > FRAME * len(IDS):
            raise ValueError("excess frames")
        return remember(raw.ljust(FRAME * len(IDS), b"\0"))[:len(raw)//FRAME]
    votes = np.array(json.loads(model.read_bytes())["votes"])
    if votes.shape != (GROUPS, 1 << BITS) or not np.issubdtype(votes.dtype, np.integer):
        raise ValueError("invalid locator weights")
    # All left windows precede all right windows within each scale.
    xs = np.repeat([*range(8, 17), *range(31, 40)], HEIGHT)
    ys = np.tile(np.arange(HEIGHT), 18)
    windows = np.stack([window_indices(xs, ys, *s) for s in SCALES])
    tests = comparisons()
    answers = []
    for frame in np.frombuffer(raw, dtype=np.uint8).reshape(-1, FRAME):
        patch = frame[windows].reshape(-1, 49).astype(np.int16)
        scores = votes[np.arange(GROUPS), leaves(patch, tests)].sum(axis=1)
        left, right = scores.reshape(len(SCALES), 2, -1).max(axis=(0, 2))
        answers.append(int(right > left))
    return answers


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="stage", required=True)
    fit = subs.add_parser("train")
    for arg in ("cache", "old", "output"):
        fit.add_argument(arg, type=Path)
    subs.add_parser("observe").add_argument("--model", type=Path)
    args = cli.parse_args()
    if args.stage == "train":
        train(args.cache, args.old, args.output)
    else:
        sys.stdout.write("".join("LR"[b] for b in directions(sys.stdin.buffer.read(), args.model)))
