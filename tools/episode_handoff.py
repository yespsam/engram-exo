"""Send experiences through the waveform channel, exit the sender, then start an archive-only reader."""
import argparse
from itertools import product
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from engram.episode_reader import EPISODES, IDS, OBJECTS, RANK_SEED
from engram.retest_policy import selection
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, signal
from tools.odor_memory import CUES
from tools.paired_packet_demo import digest
from tools.repeated_memory import Episodes
from tools.retry_simulation import LABEL, cold_events, decode

SEED = 43101


def describe(item, first, last):
    return dict(object=OBJECTS[LABEL[item]], first=LABEL[first], last=LABEL[last])


def experience():
    histories = list(product((0, 1), repeat=3)) * 4
    order = np.random.default_rng([SEED, 1]).permutation(len(histories))
    bits, references = [], []
    for i, index in enumerate(order):
        item, start, finish = histories[index]
        memory = Episodes()
        for side in (start, finish):
            memory.experience(CUES[item], side)
        # Read back the visited object and its two indexed reports from the old instance.
        remembered_item = CUES.index(memory.events[0][0])
        visits = memory.reports()[2*remembered_item:2*remembered_item + 2]
        if [state for state, _ in visits] != ["remembered", "remembered"]:
            raise ValueError("old instance lost a planned visit")
        remembered_start = visits[0][1] ^ int(i % 4 == 0)
        remembered_end = visits[1][1]
        bits.extend((remembered_item, remembered_start, remembered_end))
        references.append(dict(world=describe(item, start, finish),
                               old=describe(remembered_item, remembered_start, remembered_end)))
    return bits, references


def send(out):
    bits, references = experience()
    cal = calibration()
    for condition in ("baseline", "bias"):
        bank = out / "banks" / condition
        session = "handoff-" + condition
        waves = [signal(bits, SEED, i, 1, condition, 0) for i in range(len(bits))]
        first = cold_events(bank / "first", session, IDS, waves, decode(cal, waves), 1)
        selected = selection([e["delivery_status"] for e in first], EPISODES, RANK_SEED, prioritize=True)
        second = [signal(bits, SEED, i, 2, condition, 0) for i in selected]
        cold_events(bank / "second", session, [IDS[i] for i in selected], second, decode(cal, second), 2)
    save(out / "references.json", references)


def predict(out):
    child("tools.episode_handoff", "send", out)
    # The sender process has exited. The new process gets only the two bank paths.
    decisions = []
    for condition in ("baseline", "bias"):
        bank = out / "banks" / condition
        decisions.append(child("engram.episode_reader", bank / "first", bank / "second").stdout)
    atomic_write(out / "decisions.jsonl", b"".join(decisions))
    save(out / "receipt.json", {n: digest(out / n) for n in ("decisions.jsonl", "references.json")})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("command", choices=("predict", "send"))
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    (predict if args.command == "predict" else send)(args.output)
