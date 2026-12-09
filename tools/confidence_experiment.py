"""Lock margin flags before retests, then cold-read with the existing conflict-first policy."""
import argparse
import json
from pathlib import Path

from engram.probe_reader import IDS, allocation, bound_session, symbol
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal, signal, wave_hash
from tools.codebook_design import CONDITIONS
from tools.confidence_rules import BATCHES, FIT_SEEDS, fit_limits, grade, load_profile
from tools.offset_receiver import FixedReceiver, known_block
from tools.paired_packet_demo import digest
from tools.probe_design import pack, session_id
from tools.probe_episodes import read_isolated, transmit
from tools.recode_episodes import histories
from tools.retry_simulation import cold_events
from tools.screen_episodes import skewed_histories


def fit(out):
    receiver = FixedReceiver(calibration())
    blocks = []
    for seed in FIT_SEEDS:
        block, known = known_block(seed, receiver)
        blocks.append(dict(block, known=known))
    path = out / "profile.json"
    save(path, dict(blocks=blocks, limits=fit_limits(blocks)))
    save(out / "receipt.json", {path.name: digest(path)})


def send_scene(base, session, bits, seed, channel, receiver, limits, pin):
    ids = range(len(IDS))
    waves = [signal(bits, seed, i, 1, channel, 0) for i in ids]
    scores, legacy = receiver.measure(waves)
    events = cold_events(base / "first", session, IDS, waves, legacy, 1)
    first, flags = grade(scores, limits)
    if [e["trial_id"] for e in events] != list(IDS) or first != "".join(map(symbol, events)):
        raise ValueError("first archive and margin roster disagree")
    first_sha = digest(base / "first" / "archive.nor")
    save(base / "margin.json", dict(scores=scores, flags=flags, first_sha=first_sha,
                                    profile_sha=pin, wave_sha=wave_hash(ids, waves)))
    selected = allocation(first, str(seed), "A", None)[2]
    name = bound_session(session, "A", first_sha, None)
    transmit(base / "A", name, [IDS[i] for i in selected], bits, selected, seed, 2, channel, receiver.calibration)


def send(batch, out, profile, receipt):
    limits, pin = load_profile(profile, receipt)
    receiver = FixedReceiver(calibration())
    refs = {}
    for seed in BATCHES[batch]:
        cases = {"balanced": histories(seed), "left": skewed_histories(seed, 0),
                 "right": skewed_histories(seed, 1)}
        refs[str(seed)] = {kind: {role: [pack(r[role]) for r in rows] for role in ("world", "old")}
                           for kind, (_, rows) in cases.items()}
        for condition, (channel, kind) in CONDITIONS.items():
            session = session_id(seed, condition)
            send_scene(out / "banks" / session, session, cases[kind][0], seed, channel, receiver, limits, pin)
    save(out / "references.json", refs)


def predict(batch, out, profile, receipt):
    child("tools.confidence_experiment", "send", batch, out, profile, receipt)
    rows = []
    for seed in BATCHES[batch]:
        for condition in CONDITIONS:
            session = session_id(seed, condition)
            base = out / "banks" / session
            cold = read_isolated(base, "A")
            margin = json.loads((base / "margin.json").read_bytes())
            if margin["first_sha"] != cold["first_sha"]:
                raise ValueError("margin record bound to a different first bank")
            rows.append(dict(id=session, margin=margin, cold=cold))
    seal(out, rows, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    stages = cli.add_subparsers(dest="stage", required=True)
    stages.add_parser("fit").add_argument("output", type=Path)
    for name in ("send", "predict"):
        cmd = stages.add_parser(name)
        cmd.add_argument("batch", choices=BATCHES)
        for arg in ("output", "profile", "fit_receipt"):
            cmd.add_argument(arg, type=Path)
    args = cli.parse_args()
    if args.stage == "fit":
        fit(args.output)
    else:
        (send if args.stage == "send" else predict)(args.batch, args.output, args.profile, args.fit_receipt)
