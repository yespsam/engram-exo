"""Audit both closed seasons without using the planner to supply expectations."""
import argparse
from collections import deque
from datetime import date, timedelta
import gzip
import json
from pathlib import Path

from engram.active_packet import decode_sidecar
from engram.packet_bank import read_archive
from tools.sam_century_score import inspect_record
from tools.sam_room import ROOT, pack
from tools.simulated_nor_bench import digest, require, save

DOC = ROOT/'docs/sam-town'
IMAGES = ROOT/'site/robot/town/log'
ROOM_RECEIPT = '1d0e0ec3dd8ca540604d5e2bb8784216fbca2278be0f2170d73d57fa6ee896bd'
ROOM_SCORE = '3943903c0c763ae16bff8c0f176b24c04250a40a4c3b26c0272e26368064d734'
STOPS = [(2,3),(14,3),(2,7),(14,7),(2,11),(14,11),(8,3),(8,11),(8,7)]
STREET = {(x,z) for x in range(2,15) for z in range(3,12) if x in (2,8,14) or z in (3,7,11)}


def neighbors(point):
    x,z = point
    return [('N',(x,z-1)),('E',(x+1,z)),('S',(x,z+1)),('W',(x-1,z))]


def shortest(a,b,closure):
    # Work from the destination backward, then descend along the first legal shortest edge.
    goal, loc = STOPS[b], STOPS[a]
    queue, dist = deque([goal]), {goal:0}
    while queue:
        pt = queue.popleft()
        for _, p in neighbors(pt):
            if p in STREET and p != closure and p not in dist:
                dist[p] = dist[pt]+1
                queue.append(p)
    steps = ''
    while loc != goal:
        letter, loc = next((s,p) for s,p in neighbors(loc) if dist.get(p)==dist[loc]-1)
        steps += letter
    return steps


def world_record(batch,d):
    def draw(field, mod):
        return bytes.fromhex(digest(f'tide-sam-01-{batch}|{d}|{field}'.encode()))[0] % mod
    return dict(day=d, request=[draw('item',4),draw('resident',3)] if d<28 else None,
                rewards=[draw(f'reward-{i}',2) for i in range(4)],affects=[draw(f'affect-{i}',2) for i in range(4)])


def morning(d, home, visits, rewards, job):
    changes = [sum(r for j,r in zip(visits,rewards) if j == i)-5*visits[-4:].count(i) for i in range(4)]
    values = [a+b for a,b in zip(home,changes)]
    def select(scores):
        best = [j for j in range(4) if scores[j]==max(scores)]
        return best[(d-1)%len(best)]
    i = select(values)
    points = [7,i]+([job[0],job[1]+4] if job else [])+[8,7]
    block = {4:(8,9),6:(5,7)}.get(d%7)
    legs = [shortest(a,b,block) for a,b in zip(points,points[1:])]
    extra = sum(len(leg)-len(shortest(a,b,None)) for a,b,leg in zip(points,points[1:],legs))
    return dict(day=d,visit=i,values=values,withoutRoom=select(changes),job=job,stops=points,legs=legs), extra


def check_bits(rows,start,day,world,plan):
    i, job = plan['visit'], plan['job']
    events = [('09:00',i,3,1,world['rewards'][i],world['affects'][i])]
    if job:
        events.append(('14:00',*job,1,None,None))
    if day<28:
        item,who = world['request']
        if day not in (4,11,18,25):
            events.append(('17:00',item,who,1,None,None))
        events.append(('17:10',(item+1)%4,(who+1)%3,0,None,None))
    for clock,obj,who,seen,reward,feeling in events:
        stamp = (date(2001,4,11)+timedelta(days=day-1)).isoformat()+'T'+clock+':00Z'
        for value in (*divmod(obj,2),*divmod(who,2),seen,reward,feeling):
            row = rows[start]
            require(row['timestamp_utc']==stamp and row['source']=='synthetic_fixture' and
                    row['subject_id']=='sam' and row['model_version']=='sam-town-v1' and
                    row['trial_id']==f'p{start}' and row['session_id']==f'town-{day}' and
                    row['intent_label']==('unknown' if value is None else ('yes' if value else 'no')) and
                    row['delivery_status']==('unknown' if value is None else 'delivered'), 'wrong town observation')
            start += 1
    return start


def audit(batch, doc, images, receipt, home):
    meta = receipt['batches'][batch]
    files = {}
    for name in ('daily.json','decisions.jsonl','world.json'):
        files[name] = (doc/f'{batch}-{name}').read_bytes()
        require(digest(files[name])==meta['hashes'][name], 'sealed member changed')
    raw = gzip.decompress((images/f'{batch}.bin').read_bytes())
    require(digest(raw)==meta['final'], 'wrong final')
    rows = decode_sidecar(read_archive(raw)[1])
    runs, world = json.loads(files['daily.json']), json.loads(files['world.json'])
    lines = files['decisions.jsonl'].splitlines(keepends=True)
    require(len(runs)==len(world)==28 and len(lines)==29 and digest(lines[0])==meta['first'], 'missing days')
    totals = dict(days=0, deliveries=0, hearsay_skipped=0, room_changes=0, detour_days=0, extra_steps=0,
                  steps=0, cold_reads=0, transfers=0, damaged=0, visits=[0]*4)
    job, visits, rewards, cursor, prior = None, [], [], 0, b''
    for d, (run, w) in enumerate(zip(runs,world),1):
        require(w==world_record(batch,d), 'world changed')
        expected, extra = morning(d,home,visits,rewards,job)
        actual = json.loads(lines[d-1])
        correct = expected == actual
        cursor = check_bits(rows,cursor,d,w,expected)
        prior = inspect_record(run,pack(rows[:cursor]),prior,lines[d],d%7==0)
        totals['days'] += int(correct)
        totals['deliveries'] += int(correct and job is not None)
        totals['hearsay_skipped'] += int(correct and job is None and d>1)
        totals['room_changes'] += int(actual['visit'] != actual['withoutRoom'])
        totals['detour_days'] += int(extra>0)
        totals['extra_steps'] += extra
        totals['steps'] += sum(map(len,actual['legs']))
        totals['cold_reads'] += int(run['cmp']==0)
        if d%7==0:
            totals['transfers'] += 1
            totals['damaged'] += sum(run[k]['exit']!=0 and run[k]['stdout_bytes']==0 for k in ('flip','room_flip'))
        i = expected['visit']
        totals['visits'][i] += 1
        visits.append(i)
        rewards.append(w['rewards'][i])
        job = None if d in (4,11,18,25) else w['request']
    require(meta['final']==runs[-1]['image'] and cursor==len(rows), 'extra events')
    totals['closed'] = job is None and json.loads(lines[-1]) == dict(end=True,day=28,at=7)
    return totals, runs, lines


def score(doc,images,pin):
    raw = (images/'receipt.json').read_bytes()
    room = (ROOT/'site/robot/room/century/log/receipt.json').read_bytes()
    scores = (ROOT/'docs/sam-century/score.json').read_bytes()
    require(digest(raw)==pin and digest(room)==ROOM_RECEIPT and digest(scores)==ROOM_SCORE, 'seal mismatch')
    receipt = json.loads(raw)
    require(receipt['source']=='synthetic' and json.loads(scores)['passed'], 'room not qualified')
    reports = {}
    for b in 'ab':
        require(receipt['batches'][b]['room']==json.loads(room)['batches'][b]['final'], 'wrong room')
        reports[b] = audit(b,doc,images,receipt,json.loads(scores)['batches'][b]['final_counts'])
    results = {}
    for b,other in [('a','b'),('b','a')]:
        totals, _, own = reports[b]
        _, runs, peer = reports[other]
        rows = (doc/f'{b}-swap.jsonl').read_bytes().splitlines(keepends=True)
        swaps = receipt['batches'][b]['swaps']
        require(len(rows)==len(swaps)==3,'missing swap')
        totals.update(swaps=0,changed=0)
        for d, answer, log in zip([7,14,21],rows,swaps):
            require(log==[receipt['batches'][other]['room'],runs[d-1]['image'],digest(answer)],'misdelivery')
            totals['swaps'] += int(answer==peer[d])
            totals['changed'] += int(json.loads(answer)['stops'] != json.loads(own[d])['stops'])
        totals['passed'] = (totals['days']==totals['cold_reads']==28 and totals['deliveries']==23
                            and totals['hearsay_skipped']==totals['transfers']==4 and totals['damaged']==8
                            and totals['swaps']==3 and totals['changed']>0 and totals['closed'])
        results[b] = totals
    return dict(source='synthetic',batches=results,passed=all(r['passed'] for r in results.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pin',required=True)
    parser.add_argument('--doc',type=Path,default=DOC)
    parser.add_argument('--images',type=Path,default=IMAGES)
    parser.add_argument('--out',type=Path,default=ROOT/'build/sam-town/score.json')
    args = parser.parse_args()
    result = score(args.doc,args.images,args.pin)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    save(args.out,result)
    print(result)
