"""Matched synthetic signal conditions and blinded retest allocation."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from engram.paired_packets import readout
from engram.retest_policy import selection
from source_memory.paired_fixture import fixture
from source_memory.paired_send import CAL, groups
from tools.active_send import save
from tools.paired_packet_demo import digest
from tools.retry_simulation import LABEL, decode, signal_digest, transmit, waveform

SEEDS = (42011, 42012, 42013, 42014)
CONDITIONS = ("baseline", "bias", "dropout_run", "fade")
TRIALS = 60
BUDGET = 20


def calibration():
    _, _, capture = fixture()
    batches = groups(capture["green_left"], capture["green_right"])
    return [waveform(capture, events[0][0] - 100, end) for events, end in batches[:CAL]]


def signal(bits, seed, i, attempt, condition, gap_start):
    bit = bits[i]
    scalp, stim = transmit(bit, [seed, 4, i, attempt], "batch")
    if condition == "dropout_run" and gap_start <= i < gap_start + 6:
        onset = np.flatnonzero(stim.any(axis=0))[0]
        scalp[0, onset + 50] = np.nan
    if condition in ("fade", "bias"):
        if condition == "fade":
            amplitude = .060 - .050 * i / (len(bits) - 1)
            shift = (amplitude - .035) * (2*bit - 1)
        else:
            shift = .065 if seed % 2 else -.065
        for side, channel in enumerate(stim):
            starts = np.flatnonzero(np.diff(channel.astype(int), prepend=0) == 1)
            for at in starts:
                delta = shift * (1 if side == 0 else -1)
                scalp[::2, at+45:at+75] += delta
                scalp[1::2, at+45:at+75] -= delta
    return scalp, stim


def readings(rows):
    return [[row["readings"]["first"], row["readings"]["last"]] for row in rows]


def wave_hash(ids, waves):
    h = hashlib.sha256()
    for i, wave in zip(ids, waves):
        h.update(f"{i} {signal_digest(wave)}\n".encode())
    return h.hexdigest()


def block(seed, bits, condition, cal):
    n = len(bits)
    gap = int(np.random.default_rng([seed, 3]).integers(n - 5))
    first = [signal(bits, seed, i, 1, condition, gap) for i in range(n)]
    rows = decode(cal, first)
    statuses = [readout(row, "agreement")[1] for row in rows]
    priority = selection(statuses, BUDGET, seed, prioritize=True)
    random = selection(statuses, BUDGET, seed, prioritize=False)
    selected = sorted(set(priority) | set(random))
    second = [signal(bits, seed, i, 2, condition, gap) for i in selected]
    return dict(id=f"{condition}-{seed}", first=readings(rows),
                second=dict(zip(selected, readings(decode(cal, second)))),
                priority=priority, random=random, first_wave_sha256=wave_hash(range(n), first),
                second_wave_sha256=wave_hash(selected, second))


def seal(out, rows, references):
    data = b"".join((json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n").encode() for row in rows)
    atomic_write(out / "decisions.jsonl", data)
    save(out / "references.json", references)
    save(out / "receipt.json", {name: digest(out / name) for name in ("decisions.jsonl", "references.json")})


def predict(out):
    cal = calibration()
    rows, references = [], {}
    for seed in SEEDS:
        bits = np.random.default_rng([seed, 1]).permutation([0, 1] * (TRIALS // 2)).tolist()
        references[str(seed)] = [LABEL[b] for b in bits]
        for condition in CONDITIONS:
            rows.append(block(seed, bits, condition, cal))
    seal(out, rows, references)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    predict(cli.parse_args().output)
