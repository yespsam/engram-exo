"""Generate the registered virtual days. No score or reference file is given to the cold reader."""
import argparse
from array import array
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import gzip
import itertools
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from chip import spi
from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import Recording, atomic_write, encode
from engram.packet_bank import program_archive, read_archive
from tools.simulated_nor_bench import (compare, digest, disconnect, file_spi, fresh_bank, module,
                                      outcome, require, restore, save, succeeded)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'build/sam-room'
STANDS = [(1,2),(9,2),(1,6),(9,6)]
OBS = [(2,2),(8,2),(2,6),(8,6)]
DOCK = (5,7)
ITEMS = range(4)


def layout(seed, day):
    last = None
    for d in range(1,day+1):
        choices = (p for p in itertools.permutations(ITEMS) if last is None or all(a!=b for a,b in zip(p,last)))
        last = min(choices,key=lambda p:digest((f'{seed}|{d}|'+''.join(map(str,p))).encode()))
    return last


def explore():
    # No item map in the policy. Observe only when the next stand is reached.
    remaining = set(OBS)
    route = [DOCK]
    while remaining:
        queue = deque([[route[-1]]])
        visited = {*STANDS,(5,3),(5,4),(5,5),route[-1]}
        options = []
        while queue:
            path = queue.popleft()
            x,z = path[-1]
            if (x,z) in remaining:
                options.append((len(path),OBS.index((x,z)),path))
            for point in [(x,z-1),(x+1,z),(x,z+1),(x-1,z)]:
                if point not in visited and 0<=point[0]<=10 and 0<=point[1]<=8:
                    visited.add(point)
                    queue.append(path+[point])
        _,station,leg = min(options)
        remaining.remove(leg[-1])
        route.extend(leg[1:])
        yield station,leg


def append(packets, day, minute, item, place, source, reward=None, affect=None):
    bits = [item//2,item%2,place//2,place%2,source,reward,affect]
    for bit in bits:
        packets.append(dict(schema='asend.v0', intent_label='unknown' if bit is None else 'yes' if bit else 'no',
            delivery_status='unknown' if bit is None else 'delivered', confidence=None, source='synthetic_fixture',
            subject_id='sam', model_version='sam-room-v1', session_id=f'room-day-{day}', trial_id=f'p{len(packets)}',
            timestamp_utc=f'2000-03-0{day}T09:{minute:02d}:00Z'))


def pack(rows):
    # A constant synthetic clock track only. No object or route data outside the seven packets.
    wave = encode(Recording(0,'sam-clock-v1',16,array('f',[0])*len(rows),[]))
    return program_archive(wave,encode_sidecar(rows))


def day_process(batch,day,work):
    seed = 'sam-room-20261212-'+batch
    places = layout(seed,day)
    old = read_archive((work/f'{day-1}.nor').read_bytes())[1] if day>1 else b''
    rows = decode_sidecar(old) if old else []
    log = dict(batch=batch,day=day,places=places,visits=[])
    for minute,(station,leg) in enumerate(explore()):
        item = places.index(station)
        reward,affect = [int(digest(f'{seed}|{day}|{item}|{field}'.encode())[:2],16)%2
                         for field in ('reward','affect')]
        append(rows,day,minute,item,station,1,reward,affect)
        log['visits'].append(dict(item=item,leg=leg,stamp=rows[-1]['timestamp_utc'],reward=reward,affect=affect))
    for item in ITEMS:
        append(rows,day,10+item,item,(places[item]+1)%4,0)
    atomic_write(work/'input.nor',pack(rows))
    save(work/'day.json',log)


def masked(raw):
    packets = decode_sidecar(read_archive(raw)[1])
    kept = []
    for i in range(0,len(packets),7):
        group = packets[i:i+7]
        if group[0]['session_id']=='room-day-4' and group[4]['intent_label']=='yes':
            item = int(group[0]['intent_label']=='yes')*2 + int(group[1]['intent_label']=='yes')
            if item==3:
                continue
            for n in {0:[2,3],2:[6]}.get(item,[]):
                group[n].update(intent_label='unknown',delivery_status='unknown')
        kept.extend(group)
    for n,p in enumerate(kept):
        p['trial_id'] = f'p{n}'
    return pack(kept)


def robot(image,pin):
    with TemporaryDirectory() as tmp:
        atomic_write(Path(tmp)/'cold.nor',image)
        return subprocess.run(['node',ROOT/'tools/sam_room_cold.mjs',pin],cwd=tmp,capture_output=True)


def cycle(work,slug):
    bank = fresh_bank(work,slug)
    target = work/'input.nor'
    pin = digest(target.read_bytes())
    succeeded(file_spi('check-blank',None,bank))
    succeeded(file_spi('write',target,bank))
    with spi.file_chip(bank,False) as model:
        power = restore(model,disconnect(model))
    cold = work/(slug+'.nor')
    succeeded(file_spi('read',cold,bank))
    cmp_exit = compare(target,cold,0)
    raw = cold.read_bytes()
    require(digest(raw)==pin,'whole image changed')
    wave,packets,_ = read_archive(raw)
    previous = 3 if slug=='masked' else int(slug)-1
    prefix = read_archive((work/f'{previous}.nor').read_bytes())[1] if previous else b''
    require(packets.startswith(prefix),'old packets changed')
    reply = succeeded(robot(raw,pin)).stdout
    bad = bytearray(raw)
    bad[4096] ^= 1
    rejection = outcome(robot(bad,pin))
    return (dict(snapshot=slug,archive_sha256=pin,packets_sha256=digest(packets),
                 prefix_sha256=digest(prefix),wave_sha256=digest(wave),cmp_exit=cmp_exit,
                 power=power,decision_sha256=digest(reply),flip=rejection),reply,raw)


def run_batch(batch,out):
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        receipts,observations,decisions = [],[],[]
        for day in range(1,6):
            if day<=4:
                succeeded(module('tools.sam_room','day',batch,day,work))
                observations.append(json.loads((work/'day.json').read_bytes()))
            else:
                atomic_write(work/'input.nor',masked((work/'4.nor').read_bytes()))
            slug = str(day) if day<=4 else 'masked'
            info,reply,raw = cycle(work,slug)
            atomic_write(out/f'{batch}-{slug}.bin',gzip.compress(raw,mtime=0))
            receipts.append(dict(batch=batch,**info))
            decisions.append(reply)
            print(batch,slug,'cold read recorded',flush=True)
        return receipts,observations,decisions


def run(out):
    out.mkdir(parents=True,exist_ok=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        batches = list(pool.map(lambda batch:run_batch(batch,out),'ab'))
    save(out/'world.json',[event for _,log,_ in batches for event in log])
    atomic_write(out/'decisions.jsonl',b''.join(line for _,_,lines in batches for line in lines))
    save(out/'receipt.json',dict(source='synthetic',world_sha256=digest((out/'world.json').read_bytes()),
            decisions_sha256=digest((out/'decisions.jsonl').read_bytes()),
            runs=[record for runs,_,_ in batches for record in runs]))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    cmds = parser.add_subparsers(dest='cmd',required=True)
    child = cmds.add_parser('day')
    child.add_argument('batch',choices=['a','b'])
    child.add_argument('day',type=int,choices=range(1,5))
    child.add_argument('work',type=Path)
    cmds.add_parser('collect').add_argument('--out',type=Path,default=OUT/'run')
    args = parser.parse_args()
    if args.cmd=='day':
        day_process(args.batch,args.day,args.work)
    else:
        run(args.out)
