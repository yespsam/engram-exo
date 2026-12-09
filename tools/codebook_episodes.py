"""Send matched signals under ordinary and stratified random first mappings, then exit before cold recall."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from engram.codebook_reader import ARMS, archive_tag, first_bank, first_map, routing
from engram.probe_reader import IDS, PROBES, SCHEDULE, allocation, bound_session
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, seal
from tools.codebook_design import BATCHES, CONDITIONS
from tools.paired_packet_demo import digest
from tools.probe_design import pack, session_id
from tools.probe_episodes import transmit
from tools.recode_episodes import FILES, histories
from tools.screen_episodes import skewed_histories


def send_scene(base, sid, bits, seed, channel, cal):
    firsts, dispatch = {}, {}
    for screened in ("G", "D"):
        mixed = screened == "D"
        directory = base / screened
        session = "m" + sid[1:] if mixed else sid
        mask = first_map(str(seed)) if mixed else [False]*len(bits)
        physical = [bit ^ swap for bit, swap in zip(bits, mask)]
        transmit(directory / "first", session, IDS, physical, range(len(IDS)), seed, 1, channel, cal)
        observed, unit, first, pin = first_bank(directory / "first", mixed)
        if observed != session or unit != str(seed):
            raise ValueError("unexpected first bank session")
        _, _, paid = routing(first, unit, screened)
        dispatch[screened] = dict(session=session, first_sha=pin, paid=paid)
        firsts[screened] = (first, physical)
    save(base / "dispatch.json", dispatch)
    # Each first-only decision is durable before any known-direction probe can be observed.
    for screened, info in dispatch.items():
        directory = base / screened
        session = info["session"]
        first, physical = firsts[screened]
        for paid in ((True, False) if info["paid"] else (False,)):
            probe, probe_sha = None, None
            if paid:
                known = [int(c == "R") for c in SCHEDULE]
                probe = transmit(directory / "probe", session+"-probe", PROBES, known, range(len(known)),
                                 seed, 3, channel, cal)
                probe_sha = digest(directory / "probe" / "archive.nor")
            _, reverse, selected = allocation(first, str(seed), "P" if paid else "A", probe)
            name = bound_session(session, archive_tag(screened == "D", paid), info["first_sha"], probe_sha)
            retest_bits = [1 - bit for bit in physical] if reverse else physical
            transmit(directory / ("paid" if paid else "free"), name, [IDS[i] for i in selected], retest_bits,
                     selected, seed, 2, channel, cal)


def send(batch, out):
    cal = calibration()
    refs = {}
    for seed in BATCHES[batch]:
        cases = {"balanced": histories(seed), "left": skewed_histories(seed, 0), "right": skewed_histories(seed, 1)}
        refs[str(seed)] = {profile: {key: [pack(r[key]) for r in rows] for key in ("old", "world")}
                           for profile, (_, rows) in cases.items()}
        for condition, (channel, profile) in CONDITIONS.items():
            sid = session_id(seed, condition)
            send_scene(out / "banks" / sid, sid, cases[profile][0], seed, channel, cal)
    save(out / "references.json", refs)


def read_isolated(directory, arm, paid):
    retest = "paid" if paid else "free"
    with TemporaryDirectory() as tmp:
        bare = Path(tmp)
        for name in (["first", retest, "probe"] if paid else ["first", retest]):
            (bare / name).mkdir()
            for f in FILES:
                copyfile(directory / name / f, bare / name / f)
        args = ["--probe", bare / "probe"] if paid else []
        return json.loads(child("engram.codebook_reader", arm, bare / "first", bare / retest, *args).stdout)


def predict(batch, out):
    child("tools.codebook_episodes", "send", batch, out)
    rows = []
    for seed in BATCHES[batch]:
        for condition in CONDITIONS:
            sid = session_id(seed, condition)
            base = out / "banks" / sid
            dispatch = json.loads((base / "dispatch.json").read_bytes())
            row = dict(id=sid, dispatch=dispatch)
            for arm in ARMS:
                screened = "D" if arm in ("D", "M") else "G"
                paid = arm == screened and dispatch[screened]["paid"]
                row[arm] = read_isolated(base / screened, arm, paid)
            rows.append(row)
    seal(out, rows, json.loads((out / "references.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("phase", choices=("send", "predict"))
    cli.add_argument("batch", choices=BATCHES)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    (send if args.phase == "send" else predict)(args.batch, args.output)
