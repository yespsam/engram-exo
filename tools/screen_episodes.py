"""Run the screened branch before its counterfactual, then recover each answer from cold archives."""
import argparse
from itertools import product
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

import numpy as np

from engram.probe_reader import IDS, N, PROBES, SCHEDULE, allocation, bound_session
from engram.screen_reader import route
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal
from tools.episode_handoff import describe
from tools.odor_memory import CUES
from tools.paired_packet_demo import digest
from tools.probe_design import pack, session_id
from tools.probe_episodes import read_isolated, transmit
from tools.recode_episodes import FILES, histories
from tools.repeated_memory import Episodes
from tools.screen_design import BATCHES, PROFILE


def skewed_histories(seed, majority):
    values = [majority] * 3 + [1 - majority]
    targets = list(product(values, repeat=3))
    order = np.random.default_rng([seed, 12]).permutation(N)
    bits, references = [], []
    for i, index in enumerate(order):
        item, target_first, last = targets[index]
        flip = int(i % 4 == 0)
        actual_first = target_first ^ flip
        memory = Episodes()
        for side in (actual_first, last):
            memory.experience(CUES[item], side)
        remembered_item = CUES.index(memory.events[0][0])
        visits = memory.reports()[2*remembered_item:2*remembered_item + 2]
        if any(state != "remembered" for state, _ in visits):
            raise ValueError("old instance lost a planned visit")
        old = (remembered_item, visits[0][1] ^ flip, visits[1][1])
        bits.extend(old)
        references.append(dict(world=describe(item, actual_first, last), old=describe(*old)))
    return bits, references


def send_scene(base, session, bits, seed, physical_condition, cal):
    first = transmit(base / "first", session, IDS, bits, range(len(IDS)), seed, 1, physical_condition, cal)
    choice = route(base / "first")
    # Persist the first-only choice before any testing of known directions.
    save(base / "dispatch.json", choice)
    arms = ("P", "A") if choice["paid"] else ("A", "P")
    for arm in arms:
        probes, probe_sha = None, None
        if arm == "P":
            known = [int(c == "R") for c in SCHEDULE]
            probes = transmit(base / "probe", session+"-probe", PROBES, known, range(len(known)),
                              seed, 3, physical_condition, cal)
            probe_sha = digest(base / "probe" / "archive.nor")
        _, reverse, selected = allocation(first, str(seed), arm, probes)
        physical = [1 - b for b in bits] if reverse else bits
        bound = bound_session(session, arm, choice["first_sha"], probe_sha)
        transmit(base / arm, bound, [IDS[i] for i in selected], physical, selected, seed, 2, physical_condition, cal)


def send(batch, out):
    cal = calibration()
    references = {}
    for seed in BATCHES[batch]:
        cases = {"balanced": histories(seed), "left": skewed_histories(seed, 0), "right": skewed_histories(seed, 1)}
        references[str(seed)] = {profile: {key: [pack(r[key]) for r in rows] for key in ("world", "old")}
                                 for profile, (_, rows) in cases.items()}
        for condition, profile in PROFILE.items():
            session = session_id(seed, condition)
            send_scene(out / "banks" / session, session, cases[profile][0], seed,
                       "bias" if condition == "bias" else "baseline", cal)
    save(out / "references.json", references)


def read_selected(base, paid):
    arm = "P" if paid else "A"
    with TemporaryDirectory() as tmp:
        isolated = Path(tmp)
        names = ["first", arm, "probe"] if paid else ["first", arm]
        for name in names:
            (isolated / name).mkdir()
            for member in FILES:
                copyfile(base / name / member, isolated / name / member)
        args = ["--probe", isolated / "probe"] if paid else []
        return json.loads(child("engram.screen_reader", isolated / "first", isolated / arm, *args).stdout)


def predict(batch, out):
    child("tools.screen_episodes", "send", batch, out)
    rows = []
    for seed in BATCHES[batch]:
        for condition in PROFILE:
            session = session_id(seed, condition)
            base = out / "banks" / session
            dispatch = json.loads((base / "dispatch.json").read_bytes())
            screened = read_selected(base, dispatch["paid"])
            rows.append(dict(id=session, dispatch=dispatch, G=screened,
                             A=read_isolated(base, "A"), P=read_isolated(base, "P")))
    seal(out, rows, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("predict", "send"))
    cli.add_argument("batch", choices=BATCHES)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    (send if args.phase == "send" else predict)(args.batch, args.output)
