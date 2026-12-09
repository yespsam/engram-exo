"""Send matched trials, stop the sender, then seal both policies' independent archive reads."""
import argparse
import json
from pathlib import Path

from engram.probe_reader import IDS, allocation, bound_session
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal, signal, wave_hash
from tools.paired_packet_demo import digest
from tools.probe_design import pack, session_id
from tools.probe_episodes import read_isolated, transmit
from tools.recode_episodes import histories
from tools.retry_simulation import cold_events, decode
from tools.screen_episodes import skewed_histories
from tools.single_gap_design import ARMS, BATCHES, CONDITIONS


def send_scene(base, session, bits, seed, channel, cal):
    first = transmit(base / "first", session, IDS, bits, range(len(IDS)), seed, 1, channel, cal)
    pin = digest(base / "first" / "archive.nor")
    choices = {arm: allocation(first, str(seed), arm, None)[2] for arm in ARMS}
    # Select both policies before sampling any retest. Shared fields use one waveform and readout.
    union = sorted(set().union(*choices.values()))
    waves = [signal(bits, seed, i, 2, channel, 0) for i in union]
    decoded = decode(cal, waves)
    index = {field: j for j, field in enumerate(union)}
    for arm, fields in choices.items():
        positions = [index[i] for i in fields]
        name = bound_session(session, arm, pin, None)
        cold_events(base / arm, name, [IDS[i] for i in fields],
                    [waves[j] for j in positions], [decoded[j] for j in positions], 2)
    save(base / "retest-waves.json", {"ids": union, "sha256": wave_hash(union, waves)})


def send(batch, out):
    cal = calibration()
    references = {}
    for seed in BATCHES[batch]:
        cases = {"balanced": histories(seed), "left": skewed_histories(seed, 0),
                 "right": skewed_histories(seed, 1)}
        references[str(seed)] = {profile: {role: [pack(r[role]) for r in rows] for role in ("old", "world")}
                                 for profile, (_, rows) in cases.items()}
        for condition, (channel, profile) in CONDITIONS.items():
            session = session_id(seed, condition)
            send_scene(out / "banks" / session, session, cases[profile][0], seed, channel, cal)
    save(out / "references.json", references)


def predict(batch, out):
    child("tools.single_gap_experiment", "send", batch, out)
    records = []
    for seed in BATCHES[batch]:
        for condition in CONDITIONS:
            session = session_id(seed, condition)
            base = out / "banks" / session
            arms = {arm: read_isolated(base, arm) for arm in ARMS}
            records.append(dict(id=session, arms=arms, waves=json.loads((base / "retest-waves.json").read_bytes())))
    seal(out, records, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("send", "predict"))
    cli.add_argument("batch", choices=BATCHES)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    (send if args.stage == "send" else predict)(args.batch, args.output)
