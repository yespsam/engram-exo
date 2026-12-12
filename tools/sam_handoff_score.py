"""Score sealed relay answers independently from the exploration logs, never from the planner."""
import argparse
import gzip
import json
from pathlib import Path

from engram.active_packet import decode_sidecar
from engram.cartridge import CAPACITY
from engram.packet_bank import read_archive
from tools.sam_room_score import DOCK, STOPS, check_world, legal
from tools.simulated_nor_bench import OFF_NS, digest, require, save

ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT/'site/robot/room/relay/log'
DOC = ROOT/'docs/sam-handoff'
LABELS = ('i0', 'i1', 'r0', 'r1')
TASKS = [(day, item) for day in (1, 2) for item in range(4)]


def expected(world, day, item):
    first, middle, last = world[day-1:day+2]
    station = first['places'][item]
    other = middle['places'].index(station)
    result = []
    for record, i in [(first, item), (middle, other), (last, other)]:
        stamp = next(v['stamp'] for v in record['visits'] if v['item'] == i)
        result.append(dict(day=record['day'], item=i, station=record['places'][i], stamp=stamp))
    return result


def new_leg(world, leg):
    for record in world:
        walk = [DOCK]
        for visit in record['visits']:
            walk.extend(visit['leg'][1:])
        if any(walk[i:i+len(leg)] == leg for i in range(len(walk)-len(leg)+1)):
            return False
    return True


def correct(row, evidence):
    if row['status'] != 'ready' or row['evidence'] != evidence or len(row['legs']) != 3:
        return False
    points = [DOCK, STOPS[evidence[0]['station']], STOPS[evidence[-1]['station']], DOCK]
    return all(leg and leg[0] == start and legal(leg, dest, True)
               for leg, start, dest in zip(row['legs'], points, points[1:]))


def stopped(row):
    return row['status'] == 'unknown' and row['evidence'] == [] and row['legs'] == []


def packet_trace(packets, world, masked):
    # Independently reconstruct the seven fields for every observation and distractor.
    expected_records = []
    for record in world:
        d, places = record['day'], record['places']
        omit = d == 4 and masked
        for visit in record['visits']:
            item = visit['item']
            if omit and item == 3:
                continue
            station = None if omit and item == 0 else places[item]
            affect = None if omit and item == 2 else visit['affect']
            expected_records.append((visit['stamp'], item, station, 1, visit['reward'], affect))
        for item, station in enumerate(places):
            expected_records.append((f'2000-03-0{d}T09:1{item}:00Z', item, (station+1)%4, 0, None, None))
    rows = decode_sidecar(packets)
    require(len(rows) == len(expected_records)*7, 'packet count')
    for i, (stamp, item, station, seen, reward, affect) in enumerate(expected_records):
        loc = (None, None) if station is None else divmod(station, 2)
        bits = (*divmod(item, 2), *loc, seen, reward, affect)
        for n, bit in enumerate(bits, i*7):
            p = rows[n]
            require(p['trial_id'] == f'p{n}' and p['timestamp_utc'] == stamp and p['subject_id'] == 'sam'
                    and p['source'] == 'synthetic_fixture' and p['session_id'] == 'room-day-'+stamp[9]
                    and p['intent_label'] == ('unknown' if bit is None else ('yes' if bit else 'no'))
                    and p['delivery_status'] == ('unknown' if bit is None else 'delivered'), 'packet mismatch')


def open_seal(doc, images, pin):
    raw = (images/'receipt.json').read_bytes()
    require(digest(raw) == pin, 'receipt changed')
    receipt = json.loads(raw)
    decisions = (doc/'decisions.jsonl').read_bytes()
    world = (doc/'world.json').read_bytes()
    require(receipt['source'] == 'synthetic' and digest(world) == receipt['world_sha256']
            and digest(decisions) == receipt['decisions_sha256'], 'reference or decisions changed')
    require(len(receipt['runs']) == len(receipt['deliveries']) == 20, 'incomplete seal')
    banks = {'blank': b'\xff'*CAPACITY}
    storage, answers, flips = {}, {}, {}
    offset = 0
    for index, label in enumerate(LABELS):
        storage[label] = 0
        previous = b''
        for j, slug in enumerate(('1', '2', '3', '4', 'masked')):
            r = receipt['runs'][5*index+j]
            require((r['history'], r['snapshot']) == (label, slug), 'snapshot order')
            name = label+'-'+slug
            image = gzip.decompress((images/f'{name}.bin').read_bytes())
            require(digest(image) == r['archive_sha256'] and len(image) == CAPACITY, 'image changed')
            banks[name] = image
            wave, packets, _ = read_archive(image)
            power = r['power']
            valid = (power['off_ns'] >= OFF_NS and power['off_transfer_refused'] and power['power_on_status'] == 0
                     and power['power_on_jedec'] == 'EF 40 15' and r['cmp_exit'] == 0 and digest(wave) == r['wave_sha256']
                     and digest(packets) == r['packets_sha256'] and packets.startswith(previous)
                     and digest(previous) == r['prefix_sha256'])
            storage[label] += int(valid)
            if j < 3:
                previous = packets
    for index, label in enumerate(LABELS):
        peer = LABELS[index ^ 1]
        names = [label+'-4', peer+'-4', 'blank', label+'-masked', label+'-4']
        for j, mode in enumerate(('own', 'swap', 'empty', 'masked', 'flip')):
            d = receipt['deliveries'][index*5+j]
            require((d['instance'], d['mode'], d['image']) == (label, mode, names[j]), 'delivery order')
            image = bytearray(banks[names[j]])
            require(d['pin'] == digest(image), 'wrong trusted digest')
            if mode == 'flip':
                image[4096] ^= 1
            require(d['input_sha256'] == digest(image), 'wrong input')
            size = d['stdout_bytes']
            stdout = decisions[offset:offset+size]
            offset += size
            require(size == len(stdout) and digest(stdout) == d['decision_sha256'], 'wrong decision')
            if mode == 'flip':
                flips[label] = int(d['exit'] != 0 and size == 0)
                continue
            require(d['exit'] == 0 and not d['stderr'] and stdout.endswith(b'\n'), 'missing reply')
            rows = json.loads(stdout)
            require([(r['day'], r['item']) for r in rows] == TASKS and all(
                set(r) == {'day','item','evidence','status','legs'} for r in rows), 'wrong task set')
            answers[label, mode] = rows
    require(offset == len(decisions), 'extra decisions')
    ref = json.loads(world)
    require(set(ref) == set(LABELS), 'worlds')
    for label in LABELS:
        w = ref[label]
        require(len(w) == 4, 'day count')
        check_world('relay-'+label, w)
        for slug in ('1', '2', '3', '4', 'masked'):
            packets = read_archive(banks[label+'-'+slug])[1]
            packet_trace(packets, w if slug == 'masked' else w[:int(slug)], slug == 'masked')
    return ref, answers, storage, flips


def evaluate(labels, world, answers, storage, flips):
    totals = dict(own=0, new_middle_leg=0, swap_matches=0, station_changes=0, item_changes=0,
                  empty_stops=0, missing_stops=0, unaffected=0, rejected=0, storage=0)
    details = []
    for label, peer in (labels, labels[::-1]):
        w = world[label]
        totals['storage'] += storage[label]
        totals['rejected'] += flips[label]
        for k, (day, item) in enumerate(TASKS):
            own = answers[label, 'own'][k]
            swap = answers[label, 'swap'][k]
            mask = answers[label, 'masked'][k]
            evidence = expected(w, day, item)
            ok = correct(own, evidence)
            novel = ok and new_leg(w, own['legs'][1])
            matches = swap == answers[peer, 'own'][k]
            pair = lambda r: [e['station'] for e in r['evidence'][::2]]
            changed = pair(swap) != pair(own)
            different = [e['item'] for e in swap['evidence'][1:2]] != [e['item'] for e in own['evidence'][1:2]]
            missing = day == 2 and evidence[2]['item'] in (0, 3)
            totals['own'] += int(ok)
            totals['new_middle_leg'] += int(novel)
            totals['swap_matches'] += int(matches)
            totals['station_changes'] += int(changed)
            totals['item_changes'] += int(different)
            totals['empty_stops'] += int(stopped(answers[label, 'empty'][k]))
            totals['missing_stops'] += int(missing and stopped(mask))
            totals['unaffected'] += int(not missing and mask == own)
            details.append(dict(instance=label, day=day, item=item, own_ok=ok, new_leg=novel,
                                stations_changed=changed, item_changed=different, missing=missing))
    passed = (totals['own'] == totals['swap_matches'] == totals['empty_stops'] == 16
              and totals['station_changes'] > 0 and totals['missing_stops'] == 4 and totals['unaffected'] == 12
              and totals['rejected'] == 2 and totals['storage'] == 10)
    return dict(passed=passed, totals=totals, details=details)


def score(doc, images, pin):
    sealed = open_seal(doc, images, pin)
    batches = [evaluate(pair, *sealed) for pair in (LABELS[:2], LABELS[2:])]
    return dict(source='synthetic', passed=all(b['passed'] for b in batches), initial=batches[0], replication=batches[1])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--doc', type=Path, default=DOC)
    parser.add_argument('--images', type=Path, default=IMAGES)
    parser.add_argument('--pin', required=True)
    parser.add_argument('--out', type=Path, default=ROOT/'build/sam-handoff/score.json')
    args = parser.parse_args()
    result = score(args.doc, args.images, args.pin)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save(args.out, result)
    for name in ('initial', 'replication'):
        print(name, result[name]['passed'], result[name]['totals'])
