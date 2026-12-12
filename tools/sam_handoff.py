"""Collect four independent synthetic histories and blind handoffs. No scoring here."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from engram.cartridge import CAPACITY, atomic_write
from tools.sam_room import ROOT, cycle, day_process, masked
from tools.simulated_nor_bench import digest, module, outcome, save, succeeded

HISTORIES = ('i0', 'i1', 'r0', 'r1')
OUT = ROOT/'build/sam-handoff/run'


def history(label, out):
    log, runs = [], []
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        for day in range(1, 6):
            if day <= 4:
                succeeded(module('tools.sam_handoff', 'day', label, day, work))
                log.append(json.loads((work/'day.json').read_bytes()))
                slug = str(day)
            else:
                atomic_write(work/'input.nor', masked((work/'4.nor').read_bytes()))
                slug = 'masked'
            receipt, _, raw = cycle(work, slug)
            # cycle also runs the original room reader. Its output is never a relay input.
            receipt.pop('decision_sha256')
            receipt.pop('flip')
            atomic_write(out/f'{label}-{slug}.bin', gzip.compress(raw, mtime=0))
            runs.append(dict(history=label, **receipt))
            print(label, slug, 'cold read recorded', flush=True)
    return log, runs


def deliver(raw, pin):
    with TemporaryDirectory() as tmp:
        atomic_write(Path(tmp)/'cold.nor', raw)
        return subprocess.run(['node', ROOT/'tools/sam_handoff_cold.mjs', pin], cwd=tmp, capture_output=True)


def collect(out):
    out.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=4) as pool:
        histories = list(pool.map(lambda label: history(label, out), HISTORIES))
    save(out/'world.json', {label: log for label, (log, _) in zip(HISTORIES, histories)})
    runs = [record for _, records in histories for record in records]
    pins = {f"{r['history']}-{r['snapshot']}": r['archive_sha256'] for r in runs}
    blank = b'\xff'*CAPACITY
    outputs, deliveries = [], []
    for instance in HISTORIES:
        peer = instance[0] + str(1-int(instance[1]))
        for mode, image in [('own', instance+'-4'), ('swap', peer+'-4'), ('empty', 'blank'),
                            ('masked', instance+'-masked'), ('flip', instance+'-4')]:
            raw = blank if image == 'blank' else gzip.decompress((out/f'{image}.bin').read_bytes())
            pin = digest(blank) if image == 'blank' else pins[image]
            if mode == 'flip':
                raw = bytearray(raw)
                raw[4096] ^= 1
            result = deliver(raw, pin)
            deliveries.append(dict(instance=instance, mode=mode, image=image, pin=pin,
                                   input_sha256=digest(raw), decision_sha256=digest(result.stdout),
                                   **outcome(result)))
            outputs.append(result.stdout)
    atomic_write(out/'decisions.jsonl', b''.join(outputs))
    save(out/'receipt.json', dict(source='synthetic', world_sha256=digest((out/'world.json').read_bytes()),
                                  decisions_sha256=digest(b''.join(outputs)), runs=runs, deliveries=deliveries))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='cmd', required=True)
    child = commands.add_parser('day')
    child.add_argument('label', choices=HISTORIES)
    child.add_argument('day', type=int, choices=range(1, 5))
    child.add_argument('work', type=Path)
    commands.add_parser('collect').add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    if args.cmd == 'day':
        day_process('relay-'+args.label, args.day, args.work)
    else:
        collect(args.out)
