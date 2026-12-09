"""Transmit old synthetic event reports and hand each neutral archive to an isolated cold reader."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from engram.cartridge import atomic_write
from engram.event_affect_reader import FILES, STAMP, ledger, witness
from engram.packet_bank import program_archive, read_archive, write_members
from engram.paired_packets import readout
from engram.probe_reader import IDS, allocation
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration, signal
from tools.event_affect_design import BATCHES, CONDITIONS, LOGS, erase, merged, reassociate, schedule
from tools.odor_memory import CUES
from tools.ownership_design import write_rows
from tools.paired_packet_demo import digest
from tools.repeated_memory import Episodes
from tools.retry_simulation import decode, signal_digest


def publish_bank(dest, codes):
    expected = program_archive(witness(), ledger(codes), created_at=STAMP)
    with TemporaryDirectory() as tmp:
        source, device, cold = (Path(tmp)/n for n in ("source", "software-nor", "readback"))
        atomic_write(source, expected)
        child("chip.spi", "write", source, "--file-bank", device)
        child("chip.spi", "read", cold, "--file-bank", device)
        image = cold.read_bytes()
    if image != expected:
        raise ValueError("software NOR readback differs")
    _, sidecar, manifest = read_archive(image)
    write_members(dest, (image, sidecar, manifest), names=FILES)


def observe(cal, bits, seed, indices, attempt):
    waves = [signal(bits, seed, i, attempt, "baseline", 0) for i in indices]
    codes = []
    for row in decode(cal, waves):
        label, status = readout(row, "agreement")
        codes.append({"left":"L", "right":"R"}.get(label, "x" if status == "retry" else "-"))
    return "".join(codes), [signal_digest(w) for w in waves]


def transmit(base, seed, rows, cal):
    bits = [bit for visit in rows for bit in visit]
    first, first_waves = observe(cal, bits, seed, range(len(IDS)), 1)
    selected = allocation(first, str(seed), "A", None)[2]
    second, second_waves = observe(cal, bits, seed, selected, 2)
    trace = dict(first=first, selected=selected, second=second,
                 first_wave_sha=first_waves, second_wave_sha=second_waves)
    codes = merged(trace, seed)
    publish_bank(base, codes)
    return trace, codes


def old_instance(seed, base):
    environment, design = schedule(seed)
    memory = Episodes()
    reported = []
    for item, place, feeling in environment:
        memory.experience(CUES[2*item + place], feeling)
        cue, _, recorded = memory.events[-1]
        index = CUES.index(cue)
        reported.append([index//2, index%2, recorded])
    # Persist the original per-visit report before any intervention or generation of channel waveforms.
    write_rows(base/"reports.jsonl", [dict(seed=seed, visits=reported)])
    write_rows(base/"interventions.jsonl", [dict(seed=seed, environment=environment, **design)])
    cal = calibration()
    original, codes = transmit(base/"intact", seed, reported, cal)
    publish_bank(base/"missing", erase(codes, design["missing_slots"]))
    shuffled, _ = transmit(base/"shuffled", seed, reassociate(reported, design), cal)
    write_rows(base/"transmissions.jsonl", [dict(seed=seed, intact=original, shuffled=shuffled,
               files={c:{n:digest(base/c/n) for n in FILES} for c in CONDITIONS})])


def predict(batch, out):
    decisions = []
    for seed in BATCHES[batch]:
        base = out/"banks"/str(seed)
        child("tools.event_affect_experiment", "old", seed, base)
        for condition in CONDITIONS:
            with TemporaryDirectory() as tmp:
                bare = Path(tmp)/"archive"
                bare.mkdir()
                for name in FILES:
                    copyfile(base/condition/name, bare/name)
                read = json.loads(child("engram.event_affect_reader", bare).stdout)
            decisions.append(dict(seed=seed, condition=condition, read=read))
    write_rows(out/"decisions.jsonl", decisions)
    for name in LOGS[1:]:
        atomic_write(out/name, b"".join((out/"banks"/str(seed)/name).read_bytes() for seed in BATCHES[batch]))
    save(out/"receipt.json", {name:digest(out/name) for name in LOGS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage", required=True)
    old = sub.add_parser("old")
    old.add_argument("seed", type=int)
    old.add_argument("output", type=Path)
    batch = sub.add_parser("predict")
    batch.add_argument("batch", choices=BATCHES)
    batch.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.stage == "old":
        old_instance(args.seed, args.output)
    else:
        predict(args.batch, args.output)
