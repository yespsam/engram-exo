"""Check the blind daily replies from the world log. Never calls the JS reader."""
import argparse
from datetime import date, timedelta
import gzip
import itertools
import json
from pathlib import Path

from engram.active_packet import decode_sidecar
from engram.packet_bank import read_archive
from tools.sam_room import ROOT, pack
from tools.simulated_nor_bench import OFF_NS, digest, require, save

DOC = ROOT/'docs/sam-century'
IMAGES = ROOT/'site/robot/room/century/log'
ITEMS = range(4)


def json_hash(x):
    return digest(json.dumps(x, separators=(',', ':')).encode())


def inspect_record(record, image, previous, line, move):
    wave, packets, _ = read_archive(image)
    require(record['image'] == digest(image) and record['reply'] == digest(line)
            and record['prefix'] == digest(previous) and record['packets'] == digest(packets)
            and record['wave'] == digest(wave) and packets.startswith(previous)
            and len(packets) > len(previous), 'sealed bytes or prefix differ')
    require(('power' in record) == ('flip' in record) == move, 'wrong transition')
    if move:
        p = record['power']
        require(p['off_ns'] >= OFF_NS and p['off_transfer_refused'] and p['power_on_status'] == 0
                and p['power_on_jedec'] == 'EF 40 15', 'power check failed')
    return packets


def check_reference(batch, day, log, last):
    base = f'sam-room-100-{batch}1|{day}|'
    options = (p for p in itertools.permutations('0123') if last is None or all(x!=y for x,y in zip(p,last)))
    places = min(options, key=lambda p: digest((base+''.join(p)).encode()))
    visits = []
    for station in [2,0,1,3]:
        i = places.index(str(station))
        fields = [int(digest(f'{base}{i}|{k}'.encode())[1],16)&1 for k in ('reward','affect')]
        visits.append([i, station, *fields])
    require(log == [day, visits], 'world mismatch')
    return places


def expected(day, visits, counts):
    omit = {period: (day//period)%4 if day%period == 0 else None for period in (13,17,19)}
    records = [None]*4
    for n, (i, station, reward, feeling) in enumerate(visits):
        heard = (station+1)%4
        if omit[13] == i:
            records[i] = [None,None,None,None,heard]
            continue
        stamp = (date(2000,12,31)+timedelta(days=day)).isoformat()+f'T09:0{n}:00Z'
        records[i] = [stamp, None if omit[17] == i else station,
                      None if omit[19] == i else feeling, reward, heard]
        counts[i] += reward
    return [day, records, counts[:], [i for i in ITEMS if counts[i] == max(counts)]]


def score_batch(batch, doc, images, seal):
    content = {}
    for name in ('world.json','decisions.jsonl','daily.json'):
        content[name] = (doc/f'{batch}-{name}').read_bytes()
        require(digest(content[name]) == seal['hashes'][name], 'member changed')
    final = gzip.decompress((images/f'{batch}.bin').read_bytes())
    require(digest(final) == seal['final'], 'final archive changed')
    rows = decode_sidecar(read_archive(final)[1])
    log, runs = json.loads(content['world.json']), json.loads(content['daily.json'])
    replies = content['decisions.jsonl'].splitlines(keepends=True)
    require(len(replies) == len(log) == len(runs) == 100, 'incomplete run')
    days, counts, last, previous, cursor = [], [0]*4, None, b'', 0
    result = dict(queries=0, located=0, relay_only=0, missing_location=0, missing_affect=0, tied_days=0,
                  history_checks=0, unknown_future=0, cold_reads=0, transfers=0, flip_rejected=0)
    for d, (world, run, line) in enumerate(zip(log, runs, replies), 1):
        cursor += 49 if d%13 == 0 else 56
        previous = inspect_record(run, pack(rows[:cursor]), previous, line, d%10 == 0)
        last = check_reference(batch, d, world, last)
        today = expected(d, world[1], counts)
        days.append(today)
        answer, history_hash, future = json.loads(line)
        result['queries'] += sum(answer[0] == d and answer[1][i] == today[1][i] and answer[2:] == today[2:]
                                 for i in ITEMS)
        for stamp, place, affect, _, _ in answer[1]:
            result['located'] += int(place is not None)
            result['relay_only'] += int(stamp is None and place is None)
            result['missing_location'] += int(stamp is not None and place is None)
            result['missing_affect'] += int(stamp is not None and affect is None)
        result['tied_days'] += int(len(answer[3]) > 1)
        result['history_checks'] += int(history_hash == json_hash(days))
        result['unknown_future'] += 4*int(future == [d+1, [[None]*5]*4, None, []])
        result['cold_reads'] += int(run['cmp'] == 0)
        if d%10 == 0:
            result['transfers'] += 1
            result['flip_rejected'] += int(run['flip']['exit'] != 0 and run['flip']['stdout_bytes'] == 0)
    require(cursor == len(rows) and runs[-1]['image'] == seal['final'], 'wrong extent')
    result['final_counts'] = counts
    result['passed'] = (result['queries'] == result['unknown_future'] == 400 and
                        result['history_checks'] == result['cold_reads'] == 100 and
                        result['transfers'] == result['flip_rejected'] == 10)
    return result


def score(doc, images, pin):
    raw = (images/'receipt.json').read_bytes()
    require(digest(raw) == pin, 'receipt changed')
    seal = json.loads(raw)
    require(seal['source'] == 'synthetic', 'wrong source')
    results = {b: score_batch(b, doc, images, seal['batches'][b]) for b in 'ab'}
    return dict(source='synthetic', batches=results, passed=all(r['passed'] for r in results.values()))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pin', required=True)
    parser.add_argument('--doc', type=Path, default=DOC)
    parser.add_argument('--images', type=Path, default=IMAGES)
    parser.add_argument('--out', type=Path, default=ROOT/'build/sam-century/score.json')
    args = parser.parse_args()
    result = score(args.doc, args.images, args.pin)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, result)
    print(result, flush=True)
