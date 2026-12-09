"""Prepare independent repeated-visit histories, deliver one cold archive per fresh reader, seal before scoring."""
import argparse
import json
from pathlib import Path
from random import Random
from shutil import copyfile
import subprocess
import sys
from tempfile import TemporaryDirectory

from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import atomic_write
from engram.ownership_reader import FILES, INDEX, SESSION, STAMPS
from engram.packet_bank import program_archive, read_archive, write_members
from engram.probe_reader import IDS, allocation
from tools.active_send import save
from tools.active_send_archive import child
from tools.budget_stress import calibration
from tools.odor_memory import CUES
from tools.ownership_design import BATCHES, CONDITIONS, LOGS, removed_fields, write_rows
from tools.paired_packet_demo import digest
from tools.probe_episodes import transmit
from tools.repeated_memory import Episodes


def schedules(seed):
    env = Random(f"ownership/events/{seed}")
    schedules = [[], []]
    for _ in range(16):
        feedback = [env.randrange(2) for _ in range(4)]
        for source, blocks in enumerate(schedules):
            order = [0, 0, 1, 1]
            env.shuffle(order)
            visits = [0, 0]
            events = []
            for cue in order:
                value = feedback[2*cue + visits[cue]] ^ source
                events.append([cue, value])
                visits[cue] += 1
            blocks.append(events)
    return schedules


def write_cold(directory, wave, packets):
    image = program_archive(wave, encode_sidecar(packets), created_at=STAMPS["f"])
    with TemporaryDirectory() as tmp:
        src, chip, restored = (Path(tmp)/n for n in ("source", "file-nor", "restored"))
        atomic_write(src, image)
        child("chip.spi", "write", src, "--file-bank", chip)
        child("chip.spi", "read", restored, "--file-bank", chip)
        recovered = restored.read_bytes()
    if recovered != image:
        raise ValueError("software NOR readback differs")
    _, ledger, manifest = read_archive(recovered)
    write_members(directory, (recovered, ledger, manifest), names=FILES)


def old_instance(seed, base, blocks):
    bits = []
    for events in blocks:
        memory = Episodes()
        for cue, reward in events:
            memory.experience(CUES[cue], reward)
        for slot, (state, value) in enumerate(memory.reports()[:4]):
            if state != "remembered":
                raise ValueError("old instance has an unexpected visit gap")
            bits.extend((slot//2, slot%2, value))
    cal = calibration()
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        first = transmit(tmp/"f", SESSION, ["f-"+i for i in IDS], bits, range(len(IDS)), seed, 1, "baseline", cal)
        selected = allocation(first, str(seed), "A", None)[2]
        transmit(tmp/"r", SESSION, ["r-"+IDS[i] for i in selected], bits, selected, seed, 2, "baseline", cal)
        wave = (tmp/"f"/"waveform.exo").read_bytes()
        packets = [p for side in ("f", "r") for p in decode_sidecar((tmp/side/FILES[1]).read_bytes())]
    write_cold(base/"full", wave, packets)
    removed = removed_fields()
    retained = [p for p in packets if INDEX[p["trial_id"].split("-", 1)[1]] not in removed]
    write_cold(base/"partial", wave, retained)


def pins(directory):
    return {name: digest(directory/name) for name in FILES}


def prepare(batch, out):
    events_log, catalog = [], []
    for seed in BATCHES[batch]:
        identities = Random(f"ownership/identities/{seed}")
        actors = ["old-K", "old-M"]
        identities.shuffle(actors)
        for slot, blocks in enumerate(schedules(seed)):
            trace = f"{identities.getrandbits(96):024x}"
            # The observer records chronological environment inputs, independent of the old instance's reports.
            events_log.append(dict(seed=seed, trace=trace, actor=actors[slot], blocks=blocks))
            base = out / "banks" / str(seed) / str(slot)
            subprocess.run([sys.executable, "-m", "tools.archive_ownership", "old", str(seed), str(base)],
                           input=json.dumps(blocks).encode(), check=True)
            catalog.append(dict(seed=seed, slot=slot, trace=trace, full=pins(base/"full"), partial=pins(base/"partial")))
    write_rows(out/"events.jsonl", events_log)
    # Dispatchers need opaque loading tickets, never the named event log.
    write_rows(out/"loading.jsonl", catalog)


def predict(batch, out):
    child("tools.archive_ownership", "prepare", batch, out)
    loading = [json.loads(line) for line in (out/"loading.jsonl").read_bytes().splitlines()]
    tickets = {(r["seed"], r["slot"]): r for r in loading}
    decisions, deliveries = [], []
    for seed in BATCHES[batch]:
        start = Random(f"ownership/delivery/{seed}").randrange(2)
        for condition in CONDITIONS:
            for seat in (0, 1):
                slot = seat ^ start ^ int(condition == "swap")
                form = "partial" if condition == "missing" else "full"
                source = out / "banks" / str(seed) / str(slot) / form
                ticket = tickets[seed, slot]
                key = f"{seed}/{condition}/{seat}"
                with TemporaryDirectory() as tmp:
                    bare = Path(tmp)/"archive"
                    bare.mkdir()
                    for name in FILES:
                        copyfile(source/name, bare/name)
                    copied = pins(bare)
                    if copied != ticket[form]:
                        raise ValueError("dispatched bytes differ from loading ticket")
                    deliveries.append(dict(id=key, files=copied, trace=None if condition == "unlinked" else ticket["trace"]))
                    observed = json.loads(child("engram.ownership_reader", bare).stdout)
                decisions.append(dict(id=key, read=observed))
    write_rows(out/"decisions.jsonl", decisions)
    write_rows(out/"deliveries.jsonl", deliveries)
    save(out/"receipt.json", {name: digest(out/name) for name in LOGS})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    old = sub.add_parser("old")
    old.add_argument("seed", type=int)
    old.add_argument("output", type=Path)
    for stage in ("prepare", "predict"):
        cmd = sub.add_parser(stage)
        cmd.add_argument("batch", choices=BATCHES)
        cmd.add_argument("output", type=Path)
    args = cli.parse_args()
    if args.command == "old":
        old_instance(args.seed, args.output, json.load(sys.stdin))
    else:
        (prepare if args.command == "prepare" else predict)(args.batch, args.output)
