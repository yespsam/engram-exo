"""Run the preregistered A versus B8 paired synthetic cold handoff."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from engram.cartridge import atomic_write
from engram.low_confidence_reader import PROFILE_SHA, choose, flag_bytes
from engram.probe_reader import IDS, STATUS, allocation, bound_session, symbol
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal, signal, wave_hash
from tools.codebook_design import CONDITIONS
from tools.confidence_rules import grade, load_profile
from tools.low_confidence_design import BATCHES
from tools.offset_receiver import FixedReceiver
from tools.paired_packet_demo import digest
from tools.probe_design import pack, session_id
from tools.probe_episodes import read_isolated
from tools.recode_episodes import FILES, histories
from tools.retry_simulation import cold_events, decode
from tools.screen_episodes import skewed_histories


def send_scene(base, session, bits, seed, channel, receiver, limits):
    ids = range(len(IDS))
    first_waves = [signal(bits, seed, i, 1, channel, 0) for i in ids]
    scores, legacy = receiver.measure(first_waves)
    events = cold_events(base / "first", session, IDS, first_waves, legacy, 1)
    first, flags = grade(scores, limits)
    if [e["trial_id"] for e in events] != list(IDS) or first != "".join(map(symbol, events)):
        raise ValueError("cold first bank disagrees with original receiver")
    first_sha = digest(base / "first" / "archive.nor")
    flag_file = base / "flags.json"
    atomic_write(flag_file, flag_bytes(first_sha, flags))
    flag_sha = digest(flag_file)
    _, selected = choose([STATUS[c] for c in first], flags, str(seed))
    choices = {"A": allocation(first, str(seed), "A", None)[2], "B8": selected}
    save(base / "dispatch.json", dict(choices=choices, first_sha=first_sha, flag_sha=flag_sha,
                                      scores=scores, flags=flags, first_wave_sha=wave_hash(ids, first_waves)))
    union = sorted(set(choices["A"]) | set(selected))
    waves = [signal(bits, seed, i, 2, channel, 0) for i in union]
    decoded = decode(receiver.calibration, waves)
    offsets = {i: j for j, i in enumerate(union)}
    for arm, fields in choices.items():
        where = [offsets[i] for i in fields]
        name = bound_session(session, arm, first_sha, flag_sha if arm == "B8" else None)
        cold_events(base / arm, name, [IDS[i] for i in fields], [waves[j] for j in where],
                    [decoded[j] for j in where], 2)
    save(base / "retest.json", dict(ids=union, wave_sha=wave_hash(union, waves)))


def send(batch, out, profile, receipt):
    limits, pin = load_profile(profile, receipt)
    if pin != PROFILE_SHA:
        raise ValueError("wrong preregistered calibration")
    receiver = FixedReceiver(calibration())
    refs = {}
    for seed in BATCHES[batch]:
        cases = {"balanced": histories(seed), "left": skewed_histories(seed, 0),
                 "right": skewed_histories(seed, 1)}
        refs[str(seed)] = {kind: {role: [pack(r[role]) for r in rows] for role in ("old", "world")}
                           for kind, (_, rows) in cases.items()}
        for cond, (channel, kind) in CONDITIONS.items():
            session = session_id(seed, cond)
            send_scene(out / "banks" / session, session, cases[kind][0], seed, channel, receiver, limits)
    save(out / "references.json", refs)


def candidate_read(base):
    with TemporaryDirectory() as tmp:
        bare = Path(tmp)
        for name in ("first", "B8"):
            (bare / name).mkdir()
            for member in FILES:
                copyfile(base / name / member, bare / name / member)
        copyfile(base / "flags.json", bare / "flags.json")
        return json.loads(child("engram.low_confidence_reader", bare / "first", bare / "B8", bare / "flags.json").stdout)


def predict(batch, out, profile, receipt):
    child("tools.low_confidence_retest", "send", batch, out, profile, receipt)
    records = []
    for seed in BATCHES[batch]:
        for cond in CONDITIONS:
            sid = session_id(seed, cond)
            base = out / "banks" / sid
            records.append(dict(id=sid, A=read_isolated(base, "A"), B8=candidate_read(base),
                                dispatch=json.loads((base / "dispatch.json").read_bytes()),
                                retest=json.loads((base / "retest.json").read_bytes())))
    seal(out, records, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("send", "predict"))
    cli.add_argument("batch", choices=BATCHES)
    for name in ("output", "profile", "receipt"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    (send if args.stage == "send" else predict)(args.batch, args.output, args.profile, args.receipt)
