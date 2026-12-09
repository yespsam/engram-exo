"""Compare A and C using fresh synthetic histories and independent archive-only readers."""
import argparse
from itertools import product
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np

from engram.recode_episode_reader import ARMS, BATCHES, CONDITIONS, IDS, N, allocated
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal, signal
from tools.episode_handoff import describe
from tools.odor_memory import CUES
from tools.repeated_memory import Episodes
from tools.retry_simulation import cold_events, decode

SEEDS = {"initial": 46101, "replication": 46202}
FILES = ("archive.nor", "packets.asend.jsonl", "archive.manifest.json")


def histories(seed):
    world = list(product((0, 1), repeat=3)) * (N // 8)
    bits, refs = [], []
    for i, index in enumerate(np.random.default_rng([seed, 1]).permutation(N)):
        item, start, end = world[index]
        memory = Episodes()
        for side in (start, end):
            memory.experience(CUES[item], side)
        recalled_item = CUES.index(memory.events[0][0])
        visits = memory.reports()[2*recalled_item:2*recalled_item+2]
        if any(status != "remembered" for status, _ in visits):
            raise ValueError("old instance lost a planned visit")
        first = visits[0][1] ^ int(i % 4 == 0)
        last = visits[1][1]
        bits.extend((recalled_item, first, last))
        refs.append(dict(world=describe(item, start, end), old=describe(recalled_item, first, last)))
    return bits, refs


def send(batch, out):
    seed = SEEDS[batch]
    bits, refs = histories(seed)
    cal = calibration()
    for condition in CONDITIONS:
        base = out / "banks" / condition
        session = f"mem64-{batch}-{condition}"
        first = [signal(bits, seed, i, 1, condition, 0) for i in range(len(bits))]
        events = cold_events(base / "first", session, IDS, first, decode(cal, first), 1)
        if [e["trial_id"] for e in events] != list(IDS):
            raise ValueError("first bank fields differ")
        statuses = [e["delivery_status"] for e in events]
        for arm in ARMS:
            selected = allocated(statuses, batch, arm)
            physical = bits if arm == "A" else [1 - bit for bit in bits]
            second = [signal(physical, seed, i, 2, condition, 0) for i in selected]
            cold_events(base / arm, f"{session}-{arm}", [IDS[i] for i in selected], second, decode(cal, second), 2)
    save(out / "references.json", refs)


def predict(batch, out):
    child("tools.recode_episodes", "send", batch, out)
    rows = []
    for condition in CONDITIONS:
        base = out / "banks" / condition
        for arm in ARMS:
            with TemporaryDirectory() as tmp:
                isolated = Path(tmp)
                for name, bank in (("first", "first"), ("retest", arm)):
                    (isolated / name).mkdir()
                    for member in FILES:
                        copyfile(base / bank / member, isolated / name / member)
                rows.append(json.loads(child("engram.recode_episode_reader", isolated / "first", isolated / "retest").stdout))
    # Sender exited before any reader ran. Its separately saved reference is only used here for sealing.
    seal(out, rows, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("send", "predict"))
    cli.add_argument("batch", choices=BATCHES)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    (send if args.phase == "send" else predict)(args.batch, args.output)
