"""Two synthetic seasons. The isolated morning process has no access to the day's events."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from engram.active_packet import decode_sidecar
from engram.cartridge import atomic_write
from engram.packet_bank import read_archive
from tools.sam_century import compact, transfer
from tools.sam_room import ROOT, append, pack
from tools.simulated_nor_bench import compare, digest, module, outcome, require, succeeded

ROOM = ROOT/'site/robot/room/century/log'
ROOM_PIN = '1d0e0ec3dd8ca540604d5e2bb8784216fbca2278be0f2170d73d57fa6ee896bd'
OUT = ROOT/'build/sam-town/run'


def resident_day(batch, d, work):
    # Only the environment sees the random stream, after the morning plan has been saved.
    plan = json.loads((work/'plan.json').read_bytes())
    require(plan['day'] == d, 'stale plan')
    def field(k, m):
        return int(digest(f'tide-sam-01-{batch}|{d}|{k}'.encode())[:2],16)%m
    who, item = field('resident',3), field('item',4)
    rewards = [field('reward-'+str(i),2) for i in range(4)]
    affects = [field('affect-'+str(i),2) for i in range(4)]
    world = dict(day=d, request=[item,who] if d<28 else None, rewards=rewards, affects=affects)
    rows = decode_sidecar(read_archive((work/'last.nor').read_bytes())[1]) if d>1 else []
    def record(clock, obj, resident, direct, reward=None, affect=None):
        append(rows,d,0,obj,resident,direct,reward,affect)
        stamp = (date(2001,4,10)+timedelta(days=d)).isoformat()+'T'+clock+':00Z'
        for r in rows[-7:]:
            r.update(model_version='sam-town-v1',session_id=f'town-{d}',timestamp_utc=stamp)
    i = plan['visit']
    record('09:00',i,3,1,rewards[i],affects[i])
    if plan['job'] is not None:
        record('14:00',*plan['job'],1)
    if d < 28:
        if d%7 != 4:
            record('17:00',item,who,1)
        record('17:10',(item+1)%4,(who+1)%3,0)
    atomic_write(work/'world.json',compact(world))
    atomic_write(work/'input.nor',pack(rows))


def read(room, room_pin, town=None, town_pin=None):
    with TemporaryDirectory() as tmp:
        atomic_write(Path(tmp)/'room.nor', room)
        args = ['node', ROOT/'tools/sam_town_cold.mjs', room_pin]
        if town is not None:
            atomic_write(Path(tmp)/'town.nor', town)
            args.append(town_pin)
        return subprocess.run(args, cwd=tmp, capture_output=True)


def flip(image):
    data = bytearray(image)
    data[4096] ^= 1
    return data


def run(batch, out, pin):
    room = gzip.decompress((ROOM/f'{batch}.bin').read_bytes())
    require(digest(room) == pin, 'room mismatch')
    first = succeeded(read(room,pin)).stdout
    log, lines, runs, backups = [], [first], [], []
    with TemporaryDirectory() as tmp:
        previous, prior = None, b''
        for d in range(1,29):
            work = Path(tmp)/str(d)
            work.mkdir()
            atomic_write(work/'plan.json', lines[-1])
            if previous is not None:
                atomic_write(work/'last.nor', previous)
            succeeded(module('tools.sam_town','day',batch,d,work))
            log.append(json.loads((work/'world.json').read_bytes()))
            target, cold = work/'input.nor', work/'readback.nor'
            town_pin = digest(target.read_bytes())
            record = dict(image=town_pin, prefix=digest(prior))
            if d%7 == 0:
                record['power'] = transfer(work,target,cold)
            else:
                atomic_write(cold, target.read_bytes())
            record['cmp'] = compare(target,cold,0)
            previous = cold.read_bytes()
            wave, packets, _ = read_archive(previous)
            require(digest(previous) == town_pin and packets.startswith(prior) and len(packets)>len(prior),
                    'old diary changed')
            prior = packets
            reply = succeeded(read(room,pin,previous,town_pin)).stdout
            lines.append(reply)
            record.update(packets=digest(packets), wave=digest(wave), reply=digest(reply))
            if d%7 == 0:
                record['flip'] = outcome(read(room,pin,flip(previous),town_pin))
                record['room_flip'] = outcome(read(flip(room),pin,previous,town_pin))
                if d < 28:
                    backups.append((room,pin,previous,town_pin))
                print(batch,d,'week closed',flush=True)
            runs.append(record)
        atomic_write(out/f'{batch}.bin',gzip.compress(previous,mtime=0))
    files = {'world.json':compact(log), 'decisions.jsonl':b''.join(lines), 'daily.json':compact(runs)}
    for name, data in files.items():
        atomic_write(out/f'{batch}-{name}', data)
    return dict(room=pin,first=digest(first),final=runs[-1]['image'],
                hashes={k:digest(v) for k,v in files.items()}), backups


def collect(out):
    out.mkdir(parents=True, exist_ok=False)
    raw = (ROOM/'receipt.json').read_bytes()
    require(digest(raw) == ROOM_PIN, 'room receipt changed')
    pins = json.loads(raw)['batches']
    with ThreadPoolExecutor(max_workers=2) as pool:
        collection = dict(zip('ab',pool.map(lambda b:run(b,out,pins[b]['final']),'ab')))
    seal = dict(source='synthetic',batches={b:collection[b][0] for b in 'ab'})
    for b, peer in [('a','b'),('b','a')]:
        rows, swaps = [], []
        for args in collection[peer][1]:
            response = succeeded(read(*args)).stdout
            rows.append(response)
            swaps.append([args[1],args[3],digest(response)])
        atomic_write(out/f'{b}-swap.jsonl',b''.join(rows))
        seal['batches'][b]['swaps'] = swaps
    atomic_write(out/'receipt.json',compact(seal))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='cmd',required=True)
    child = commands.add_parser('day')
    child.add_argument('batch', choices=['a','b'])
    child.add_argument('day', type=int, choices=range(1,29))
    child.add_argument('work', type=Path)
    commands.add_parser('collect').add_argument('--out',type=Path,default=OUT)
    args = parser.parse_args()
    if args.cmd == 'day':
        resident_day(args.batch,args.day,args.work)
    else:
        collect(args.out)
