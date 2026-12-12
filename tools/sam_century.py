"""Four fields in a room, one hundred fresh readers per batch. No scoring here."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from chip import spi
from engram.active_packet import decode_sidecar
from engram.cartridge import atomic_write
from engram.packet_bank import read_archive
from tools.sam_room import ROOT, append, explore, layout, pack
from tools.simulated_nor_bench import (compare, digest, disconnect, file_spi, fresh_bank, module,
                                       outcome, restore, succeeded)

OUT = ROOT/'build/sam-century/run'


def compact(data):
    return json.dumps(data, separators=(',', ':'), allow_nan=False).encode()


def write_day(batch, day, work, previous):
    seed = 'sam-room-100-'+batch+'1'
    stamp = (date(2001, 1, 1)+timedelta(days=day-1)).isoformat()
    places = layout(seed, day)
    visits = []
    rows = decode_sidecar(read_archive(previous.read_bytes())[1]) if day > 1 else []
    start = len(rows)
    for minute, (station, _) in enumerate(explore()):
        item = places.index(station)
        reward, affect = [int(digest(f'{seed}|{day}|{item}|{key}'.encode())[:2],16)%2
                          for key in ('reward','affect')]
        visits.append([item, station, reward, affect])
        if day % 13 == 0 and item == day//13 % 4:
            continue
        if day % 19 == 0 and item == day//19 % 4:
            affect = None
        append(rows, day, minute, item, station, 1, reward, affect)
        if day % 17 == 0 and item == day//17 % 4:
            for row in rows[-5:-3]:
                row.update(intent_label='unknown', delivery_status='unknown')
    for item, station in enumerate(places):
        append(rows, day, 10+item, item, (station+1)%4, 0)
    for row in rows[start:]:
        row['timestamp_utc'] = stamp+'T'+row['timestamp_utc'].split('T')[1]
    atomic_write(work/'input.nor', pack(rows))
    atomic_write(work/'world.json', compact([day, visits]))


def reader(script, raw, pin):
    with TemporaryDirectory() as tmp:
        atomic_write(Path(tmp)/'cold.nor', raw)
        return subprocess.run(['node', ROOT/'tools'/script, pin], cwd=tmp, capture_output=True)


def transfer(work, target, cold):
    bank = fresh_bank(work, 'carrier')
    succeeded(file_spi('check-blank', None, bank))
    succeeded(file_spi('write', target, bank))
    with spi.file_chip(bank, False) as model:
        power = restore(model, disconnect(model))
    succeeded(file_spi('read', cold, bank))
    return power


def cold_start(work, move, prefix, script):
    target = work/'input.nor'
    pin = digest(target.read_bytes())
    cold = work/'cold.nor'
    if move:
        power = transfer(work, target, cold)
    else:
        power = None
        atomic_write(cold, target.read_bytes())
    cmp_exit = compare(target, cold, 0)
    raw = cold.read_bytes()
    wave, packets, _ = read_archive(raw)
    if digest(raw) != pin or not packets.startswith(prefix) or len(packets) <= len(prefix):
        raise ValueError('cold image or old prefix changed')
    reply = succeeded(reader(script, raw, pin)).stdout
    record = dict(image=pin, prefix=digest(prefix), packets=digest(packets), wave=digest(wave),
                  reply=digest(reply), cmp=cmp_exit)
    if move:
        bad = bytearray(raw)
        bad[4096] ^= 1
        record.update(power=power, flip=outcome(reader(script, bad, pin)))
    return cold, packets, record, reply


def run(batch, out):
    world, replies, receipts = [], [], []
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        previous, prefix = home/'none', b''
        for d in range(1, 101):
            work = home/f'carrier-{d//10}'/f'day-{d}'
            work.mkdir(parents=True)
            succeeded(module('tools.sam_century','day',batch,d,work,previous))
            world.append(json.loads((work/'world.json').read_bytes()))
            previous, prefix, record, reply = cold_start(work, d%10 == 0, prefix, 'sam_century_cold.mjs')
            receipts.append(record)
            replies.append(reply)
            if d%10 == 0:
                print(batch, d, 'handoff recorded', flush=True)
        atomic_write(out/f'{batch}.bin', gzip.compress(previous.read_bytes(), mtime=0))
    files = {'world.json': compact(world), 'decisions.jsonl': b''.join(replies), 'daily.json': compact(receipts)}
    for name, data in files.items():
        atomic_write(out/f'{batch}-{name}', data)
    return dict(final=receipts[-1]['image'], hashes={k:digest(v) for k,v in files.items()})


def collect(out):
    out.mkdir(parents=True, exist_ok=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        logs = dict(zip('ab', pool.map(lambda b: run(b, out), 'ab')))
    atomic_write(out/'receipt.json', compact(dict(source='synthetic', batches=logs)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='cmd', required=True)
    child = commands.add_parser('day')
    child.add_argument('batch', choices=['a','b'])
    child.add_argument('day', type=int, choices=range(1, 101))
    child.add_argument('work', type=Path)
    child.add_argument('previous', type=Path)
    commands.add_parser('collect').add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    if args.cmd == 'day':
        write_day(args.batch, args.day, args.work, args.previous)
    else:
        collect(args.out)
