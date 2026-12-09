"""Generate and deliver joint archives without opening blind answers against event references."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

from engram.cartridge import atomic_write
from engram.event_affect_reader import FILES, STAMP, witness
from engram.joint_reader import N_FIELDS, ledger
from engram.packet_bank import program_archive, read_archive, write_members
from tools.active_send import save
from tools.active_send_archive import child
from tools.archive_ownership import pins, schedules
from tools.budget_stress import calibration
from tools.event_affect_experiment import observe
from tools.joint_design import BATCHES, CONDITIONS, LOGS, erase, interventions, merged, selected
from tools.odor_memory import CUES
from tools.ownership_design import write_rows
from tools.paired_packet_demo import digest
from tools.repeated_memory import Episodes


def chronology(seed, stream, blocks):
    rng = Random(f"joint/valence/{seed}/{stream}")
    result = []
    for block in blocks:
        feelings = [rng.randrange(2), rng.randrange(2)]
        counts = [0, 0]
        visits = []
        for cue, feedback in block:
            visits.append([cue, feedback, feelings[cue] ^ counts[cue]])
            counts[cue] += 1
        result.append(visits)
    return result


def record(blocks):
    report = []
    for block in blocks:
        memory = Episodes()
        valences = {}
        for cue, feedback, feeling in block:
            memory.experience(CUES[cue], feedback)
            _, visit, _ = memory.events[-1]
            valences[cue, visit] = feeling
        for slot, (state, value) in enumerate(memory.reports()[:4]):
            cue, ordinal = divmod(slot, 2)
            if state != "remembered":
                raise ValueError("unexpected gap in old report")
            report.append([cue, ordinal, value, valences[cue, ordinal+1]])
    return report


def cold_write(folder, codes):
    image = program_archive(witness(), ledger(codes), created_at=STAMP)
    with TemporaryDirectory() as tmp:
        src, bank, restored = (Path(tmp)/n for n in ("image", "software-nor", "restored"))
        atomic_write(src, image)
        child("chip.spi", "write", src, "--file-bank", bank)
        child("chip.spi", "read", restored, "--file-bank", bank)
        cold = restored.read_bytes()
    if cold != image:
        raise ValueError("joint software NOR cold readback differs")
    _, sidecar, manifest = read_archive(cold)
    write_members(folder, (cold, sidecar, manifest), names=FILES)


def transmit(cal, rows, seed, changed):
    bits = [b for visit in rows for b in visit]
    first, fw = observe(cal, bits, seed, range(N_FIELDS), 1)
    indices = selected(first, seed)
    second, sw = observe(cal, bits, seed, indices, 2)
    def digest_list(hashes):
        return sha256("".join(hashes).encode("ascii")).hexdigest()
    stable = [h for i,h in enumerate(fw) if i % 4 != 3 or i//4 not in changed]
    return dict(first=first, selected=indices, second=second, first_wave_sha=digest_list(fw),
                stable_first_wave_sha=digest_list(stable), second_wave_sha=digest_list(sw))


def old(seed, stream, folder, blocks):
    reported = record(blocks)
    save(folder/"report.json", reported)
    changed, missing = interventions(seed, stream)
    shifted = [v.copy() for v in reported]
    for i in changed:
        shifted[i][3] = reported[i ^ 1][3]
    cal = calibration()
    traces = {}
    for form, rows in (("intact", reported), ("shuffled", shifted)):
        traces[form] = transmit(cal, rows, seed, changed)
        codes = merged(traces[form], seed)
        cold_write(folder/form, codes)
        if form == "intact":
            cold_write(folder/"missing", erase(codes, missing))
    save(folder/"trace.json", dict(report=reported, changed=changed, missing=missing, **traces))


def cold_delivery(source):
    with TemporaryDirectory() as tmp:
        archive = Path(tmp)/"archive"
        archive.mkdir()
        for name in FILES:
            copyfile(source/name, archive/name)
        copied = pins(archive)
        # A new isolated interpreter starts in a neutral directory with no study logs.
        root = Path(__file__).resolve().parents[1]
        launch = "import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module('engram.joint_reader',run_name='__main__')"
        result = subprocess.run([sys.executable, "-I", "-c", launch, str(root), "archive"],
                                cwd=tmp, check=True, capture_output=True)
        return copied, json.loads(result.stdout)


def predict(batch, folder):
    events, transmissions, deliveries, decisions = [], [], [], []
    for seed in BATCHES[batch]:
        identities = Random(f"joint/source/{seed}")
        actors = ["old-K", "old-M"]
        identities.shuffle(actors)
        tickets = []
        banks = folder/"banks"/str(seed)
        for stream, blocks in enumerate(schedules(seed)):
            ticket = f"{identities.getrandbits(96):024x}"
            tickets.append(ticket)
            visits = chronology(seed, stream, blocks)
            events.append(dict(seed=seed, trace=ticket, actor=actors[stream], blocks=visits))
            base = banks/str(stream)
            subprocess.run([sys.executable, "-m", "tools.joint_handoff", "old", str(seed), str(stream), str(base)],
                           input=json.dumps(visits).encode(), check=True)
            transmissions.append(dict(seed=seed, trace=ticket, stream=stream,
                                      **json.loads((base/"trace.json").read_bytes())))
        start = Random(f"joint/dispatch/{seed}").randrange(2)
        for cond in CONDITIONS:
            for seat in (0, 1):
                stream = seat ^ start ^ int(cond == "swap")
                form = cond if cond in ("shuffled", "missing") else "intact"
                ident = f"{seed}/{cond}/{seat}"
                files, read = cold_delivery(banks/str(stream)/form)
                deliveries.append(dict(id=ident, trace=None if cond == "unlinked" else tickets[stream], files=files))
                decisions.append(dict(id=ident, read=read))
    for n, rows in zip(LOGS, (decisions, events, deliveries, transmissions)):
        write_rows(folder/n, rows)
    save(folder/"receipt.json", {n: digest(folder/n) for n in LOGS})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="stage", required=True)
    p = sub.add_parser("predict")
    p.add_argument("batch", choices=BATCHES)
    o = sub.add_parser("old")
    o.add_argument("seed", type=int)
    o.add_argument("stream", type=int)
    for parser in (p,o):
        parser.add_argument("folder", type=Path)
    args = cli.parse_args()
    if args.stage == "old":
        old(args.seed, args.stream, args.folder, json.load(sys.stdin))
    else:
        predict(args.batch, args.folder)
