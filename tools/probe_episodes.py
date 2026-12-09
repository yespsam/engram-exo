"""Generate new histories, pay for probe sends, then run independent archive-only readers."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from engram.probe_reader import ARMS, IDS, PROBES, SCHEDULE, SINGLE_GAP, allocation, bound_session, symbol
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal, signal
from tools.paired_packet_demo import digest
from tools.probe_design import BATCHES, CONDITIONS, pack, session_id
from tools.recode_episodes import FILES, histories
from tools.retry_simulation import cold_events, decode


def transmit(base, session, ids, bits, indices, seed, stream, condition, cal):
    waves = [signal(bits, seed, i, stream, condition, 0) for i in indices]
    rows = decode(cal, waves)
    # Stream 3 designates independent probe noise; the probe bank is available before retesting.
    events = cold_events(base, session, ids, waves, rows, 2 if stream == 2 else 1)
    if [e["trial_id"] for e in events] != list(ids):
        raise ValueError("unexpected cold packet sequence")
    return "".join(symbol(event) for event in events)


def send(batch, out):
    cal = calibration()
    references = {}
    for seed in BATCHES[batch]:
        bits, refs = histories(seed)
        references[str(seed)] = {role: [pack(r[role]) for r in refs] for role in ("world", "old")}
        for condition in CONDITIONS:
            session = session_id(seed, condition)
            base = out / "banks" / session
            first = transmit(base / "first", session, IDS, bits, range(len(IDS)), seed, 1, condition, cal)
            first_sha = digest(base / "first" / "archive.nor")
            probe_bits = [int(c == "R") for c in SCHEDULE]
            probes = transmit(base / "probe", session+"-probe", PROBES, probe_bits, range(len(PROBES)),
                              seed, 3, condition, cal)
            probe_sha = digest(base / "probe" / "archive.nor")
            for arm in ARMS:
                use_probes = arm != "A"
                _, reverse, selected = allocation(first, str(seed), arm, probes if use_probes else None)
                physical = [1 - bit for bit in bits] if reverse else bits
                name = bound_session(session, arm, first_sha, probe_sha if use_probes else None)
                transmit(base / arm, name, [IDS[i] for i in selected], physical, selected, seed, 2, condition, cal)
    save(out / "references.json", references)


def read_isolated(base, arm):
    with TemporaryDirectory() as tmp:
        isolated = Path(tmp)
        unprobed = arm in ("A", SINGLE_GAP)
        names = ["first", arm] if unprobed else ["first", arm, "probe"]
        for name in names:
            (isolated / name).mkdir()
            for member in FILES:
                copyfile(base / name / member, isolated / name / member)
        args = [] if unprobed else ["--probe", isolated / "probe"]
        return json.loads(child("engram.probe_reader", arm, isolated / "first", isolated / arm, *args).stdout)


def predict(batch, out):
    child("tools.probe_episodes", "send", batch, out)
    rows = []
    for seed in BATCHES[batch]:
        for condition in CONDITIONS:
            base = out / "banks" / session_id(seed, condition)
            rows.extend(read_isolated(base, arm) for arm in ARMS)
    seal(out, rows, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("send", "predict"))
    cli.add_argument("batch", choices=BATCHES)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    (send if args.phase == "send" else predict)(args.batch, args.output)
