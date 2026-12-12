"""Independent world and route checks. Accept only the sealed receipt and its members."""
import argparse
from collections import deque
import gzip
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path

from engram.packet_bank import read_archive
from tools.simulated_nor_bench import OFF_NS, digest, require, save

ROOT = Path(__file__).resolve().parents[1]
STOPS = [[2,2],[8,2],[2,6],[8,6]]
DOCK = [5,7]
ITEMS = range(4)


def legal(path, dest, restart):
    obstacles = {(1,2),(9,2),(1,6),(9,6),(5,3),(5,4),(5,5)}
    if restart:
        obstacles.update({(3,5),(7,5)})
    def near(p):
        x,z = p
        return {v for v in [(x,z+1),(x,z-1),(x-1,z),(x+1,z)] if
                0<=v[0]<=10 and 0<=v[1]<=8 and v not in obstacles}
    distance = {tuple(dest):0}
    queue = deque([tuple(dest)])
    while queue:
        p = queue.popleft()
        for v in near(p)-distance.keys():
            distance[v] = distance[p]+1
            queue.append(v)
    return path[-1]==dest and len(path)==distance[tuple(path[0])]+1 and all(
        tuple(v) in near(u) for u,v in zip(path,path[1:]))


def check_world(batch,world):
    prev = None
    for d,w in enumerate(world,1):
        require(w['day']==d and w['batch']==batch,'misplaced day')
        base = f'sam-room-20261212-{batch}|{d}|'
        choices = [p for p in permutations('0123') if not prev or all(int(x)!=y for x,y in zip(p,prev))]
        picked = min(choices,key=lambda p:sha256((base+''.join(p)).encode()).digest())
        require(list(map(int,picked))==w['places'],'layout changed')
        prev = w['places']
        pos = DOCK
        todo = set(ITEMS)
        for n,v in enumerate(w['visits']):
            i = v['item']
            station = w['places'][i]
            leg = v['leg']
            require(station in todo and leg[0]==pos and legal(leg,STOPS[station],False),'invalid exploration')
            # The observer can reach each next minimum by Manhattan distance along the outer aisles.
            choice = min(todo,key=lambda j:(sum(abs(a-b) for a,b in zip(pos,STOPS[j])),j))
            require(station==choice,'wrong exploration order')
            require(v['stamp']==f'2000-03-0{d}T09:0{n}:00Z','wrong visit time')
            for field in ('reward','affect'):
                require(v[field]==sha256(f'{base}{i}|{field}'.encode()).digest()[0]&1,'wrong field')
            pos = leg[-1]
            todo.remove(station)
        require(not todo,'incomplete exploration')


def check_query(w,q,through,mask):
    day,item = q['day'],q['item']
    future = day>through
    omit = mask and day==4
    seen = not future and not (omit and item==3)
    can_locate = seen and not (omit and item==0)
    place = w[day-1]['places'][item]
    visit = next(v for v in w[day-1]['visits'] if v['item']==item)
    counts = [sum(v['reward'] for a in w[:day] for v in a['visits']
                  if v['item']==i and not (mask and i==3 and a['day']==4)) for i in ITEMS]
    fields = (q['station']==(place if can_locate else None)
              and q['source']==('unknown' if future else 'seen' if seen else 'relay')
              and q['stamp']==(visit['stamp'] if seen else None)
              and q['heard']==(None if future else (place+1)%4)
              and q['affect']==(visit['affect'] if seen and not (omit and item==2) else None)
              and q['counts']==(None if future else counts)
              and q['favorites']==([] if future else [i for i in ITEMS if counts[i]==max(counts)]))
    path = q['path']
    motion = (path and path[0]==DOCK and legal(path,STOPS[place],True)) if can_locate else path==[DOCK]
    return bool(fields and motion)


def score(doc,images,pin):
    raw = (images/'receipt.json').read_bytes()
    require(digest(raw)==pin,'receipt changed')
    receipt = json.loads(raw)
    data = (doc/'decisions.jsonl').read_bytes()
    world = (doc/'world.json').read_bytes()
    require(receipt['source']=='synthetic' and digest(world)==receipt['world_sha256'] and
            digest(data)==receipt['decisions_sha256'],'reference or decisions changed')
    ref, lines = json.loads(world),data.splitlines(keepends=True)
    require(len(ref)==8 and len(lines)==len(receipt['runs'])==10,'wrong number of runs')
    results = []
    for k,batch in enumerate('ab'):
        w = ref[4*k:4*k+4]
        check_world(batch,w)
        total = dict(complete=0,relocated=0,intermediate=0,future_stops=0,masked=0,damaged_rejected=0,storage=0)
        previous = b''
        failures = []
        for n,slug in enumerate(('1','2','3','4','masked')):
            index = k*5+n
            r,line = receipt['runs'][index], lines[index]
            require((r['batch'],r['snapshot'])==(batch,slug) and digest(line)==r['decision_sha256'],'wrong order')
            image = gzip.decompress((images/f'{batch}-{slug}.bin').read_bytes())
            require(digest(image)==r['archive_sha256'],'archive changed')
            wave,packets,_ = read_archive(image)
            power = r['power']
            valid = (power['off_ns']>=OFF_NS and power['off_transfer_refused'] and power['power_on_status']==0
                     and power['power_on_jedec']=='EF 40 15' and r['cmp_exit']==0 and digest(wave)==r['wave_sha256']
                     and digest(packets)==r['packets_sha256'] and packets.startswith(previous)
                     and digest(previous)==r['prefix_sha256'])
            if n<3:
                previous = packets
            total['storage'] += int(valid)
            total['damaged_rejected'] += int(r['flip']==dict(exit=1,stdout_bytes=0,stderr='integrity'))
            rows = json.loads(line)
            require([(q['day'],q['item']) for q in rows]==[(d,i) for d in range(1,5) for i in ITEMS],
                    'missing or duplicate query')
            for q in rows:
                day = q['day']
                if not check_query(w,q,min(n+1,4),n==4):
                    failures.append([slug,day,q['item']])
                    continue
                if n==3:
                    total['complete'] += 1
                    total['relocated'] += int(day>1)
                elif n==4:
                    total['masked'] += 1
                else:
                    total['intermediate' if day<=n+1 else 'future_stops'] += 1
        passed = not failures and total==dict(complete=16,relocated=12,intermediate=24,
            future_stops=24,masked=16,damaged_rejected=5,storage=5)
        results.append(dict(batch=batch,**total,failures=failures,passed=passed))
    return dict(source='synthetic',receipt_sha256=pin,batches=results,passed=all(r['passed'] for r in results))


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pin',required=True)
    parser.add_argument('--doc',type=Path,default=ROOT/'docs/sam-room')
    parser.add_argument('--images',type=Path,default=ROOT/'site/robot/room/log')
    parser.add_argument('--out',type=Path,default=ROOT/'build/sam-room/score.json')
    args = parser.parse_args()
    result = score(args.doc,args.images,args.pin)
    save(args.out,result)
    print(json.dumps(result,indent=2))
    require(result['passed'],'registered checks failed')
