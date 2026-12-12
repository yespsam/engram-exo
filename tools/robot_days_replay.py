"""Roll cold ASB0 snapshots forward one sealed day at a time and compare all older records."""
import argparse
import gzip
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from engram.active_packet import decode_sidecar
from engram.cartridge import HEADER, atomic_write, decode, encode
from engram.packet_bank import program_archive, read_archive
from tools.paired_recall_inputs import load
from tools.robot_archive_cases import probe
from tools.robot_days_capture import DAYS, OUT, REF, SUBJECT
from tools.robot_demo import cold_read, digest
from tools.simulated_nor_bench import OFF_NS, module, require, save, succeeded

BLIND = 'e1b8a15ee2c58dc298dff0504c0c92b758773a8306a1c5b2d69b54100859446e'


def inputs():
    data = (REF/'blind.json').read_bytes()
    require(digest(data) == BLIND and data == (OUT/'blind.json').read_bytes(), 'daily seal mismatch')
    return json.loads(data)['days']


def daily(day):
    folder = OUT/'input'/day['study_date']
    wave, ledger = (folder/name for name in ('waveform.exo', 'packets.asend.jsonl'))
    wave, ledger = wave.read_bytes(), ledger.read_bytes()
    require(digest(wave) == day['waveform_sha256'] and digest(ledger) == day['packets_sha256']
            and len(decode(wave).samples) == day['p8_count'] and digest(wave[HEADER.size:]) == day['p8_sha256'],
            'daily input differs')
    return wave, ledger


def advance(n, previous_pin):
    # Separate writer process. Older contents come only from the previous full cold image.
    day = inputs()[n-1]
    wave, ledger = daily(day)
    if n > 1:
        before = (OUT/str(n-1)/'archive.nor').read_bytes()
        require(digest(before) == previous_pin, 'previous snapshot differs')
        old, prefix, _ = read_archive(before)
        record = decode(old)
        require(len(record.samples) == day['p8_start'] and len(decode_sidecar(prefix)) == (n-1)*24,
                'wrong previous extent')
        record.samples.extend(decode(wave).samples)
        joined = encode(record)
        require(joined[HEADER.size:] == old[HEADER.size:]+wave[HEADER.size:], 'P8 prefix changed')
        ledger, wave = prefix+ledger, joined
    with TemporaryDirectory(dir=OUT) as work:
        path, pin, power = cold_read(Path(work), wave, ledger)
        raw = path.read_bytes()
    dest = OUT/str(n)
    atomic_write(dest/'archive.nor', raw)
    save(dest/'power.json', dict(**power, archive_sha256=pin))


def check_day(day, replay):
    # Check the cold plan independently against the sealed packet rows, never the study answers.
    _, ledger = daily(day)
    rows = decode_sidecar(ledger)
    require(all(replay[k] == day[k] for k in ('study_date','study_sha256','session','p8_start','p8_count'))
            and len(replay['trials']) == 12, 'wrong day or extent')
    for i, action in enumerate(replay['trials']):
        p, b = rows[i], rows[i+12]
        expected = dict(trial=p['trial_id'], word=b['notes'].split('|')[3])
        if p['delivery_status'] == 'retry':
            expected['stop'] = 'conflict'
        elif p['delivery_status'] == 'unknown':
            expected['stop'] = 'missing'
        elif b['delivery_status'] != 'delivered':
            expected['stop'] = 'unconfirmed'
        elif p['intent_label'] != b['intent_label']:
            expected['stop'] = 'mismatch'
        else:
            expected['move'] = p['intent_label']
        require(action == expected and p['trial_id'] == b['trial_id'], 'wrong day-specific action')


def reconstruct(raw, pins, days):
    wave, packets, _ = read_archive(raw)
    lines = packets.splitlines(keepends=True)
    for n, day in enumerate(days, 1):
        prefix = decode(wave)
        prefix.samples = prefix.samples[:day['p8_start']+day['p8_count']]
        rebuilt = program_archive(encode(prefix), b''.join(lines[:24*n]))
        require(digest(rebuilt) == pins[n-1], 'failed to reconstruct earlier bank')


def verify_published():
    """Rebuild all earlier images using the published final cold bank, not build/ or a simulation."""
    folder = REF.parents[1]/'site/robot/cases/days'
    raw = gzip.decompress((folder/'archive.bin').read_bytes())
    seal, power = load(folder/'seal.json'), load(folder/'power.json')
    require(digest((REF/'blind.json').read_bytes()) == BLIND == seal['blind_sha256'] and
            digest(raw) == seal['archive_sha256'] == power['archive_sha256'] == seal['versions'][-1],
            'published image or seal differs')
    days = load(REF/'blind.json')['days']
    require(len(seal['versions']) == len(power['versions']) == len(days) == len(DAYS), 'missing version')
    reconstruct(raw, seal['versions'], days)
    for day, pin, measure in zip(days, seal['versions'], power['versions']):
        require(measure['through'] == day['study_date'] and measure['archive_sha256'] == pin
                and measure['off_ns'] >= seal['minimum_off_ms']*1_000_000 >= OFF_NS
                and measure['off_transfer_refused'] and measure['cmp_exit'] == 0, 'wrong receipt')
        print(day['study_date'], pin, 'reconstructed')
    replay = succeeded(probe(raw, seal['archive_sha256'])).stdout
    require(digest(replay) == seal['replay_sha256'] and replay == (REF/'replay.json').read_bytes()
            and compare_days(json.loads(replay)['days']) == load(REF/'pairs.json'), 'published replay differs')


def compare_days(days):
    pairs = []
    for a, b in combinations(days, 2):
        other = {r['word']: r.get('move') for r in b['trials']}
        reversed_words, stopped = [], []
        for row in a['trials']:
            word = row['word']
            left, right = row.get('move'), other[word]
            if left and right and left != right:
                reversed_words.append(word)
            if bool(left) != bool(right):
                stopped.append(word)
        pairs.append(dict(dates=[a['study_date'],b['study_date']], opposite=reversed_words, move_stop=stopped))
    return pairs


def run():
    days, pins, measurements, previous = inputs(), [], [], []
    for n, day in enumerate(days, 1):
        succeeded(module('tools.robot_days_replay', '--advance', n, '--parent', pins[-1] if pins else '-'))
        raw = (OUT/str(n)/'archive.nor').read_bytes()
        power = load(OUT/str(n)/'power.json')
        pin = power['archive_sha256']
        require(power['cmp_exit'] == 0 and power['off_ns'] >= OFF_NS and power['off_transfer_refused']
                and power['power_on_status'] == 0 and power['power_on_jedec'] == 'EF 40 15' and digest(raw) == pin,
                'not cleared for playback')
        result = succeeded(probe(raw, pin)).stdout
        playback = json.loads(result)
        require(playback['subject'] == SUBJECT and len(playback['days']) == n
                and playback['days'][:-1] == previous, 'earlier day changed')
        previous = playback['days']
        check_day(day, previous[-1])
        pins.append(pin)
        measurements.append(dict(through=day['study_date'], **power))
        print(day['study_date'], power['off_ns'], 'ns, cmp=0, segments:', n, flush=True)
    require(succeeded(probe(raw, pins[-1])).stdout == result, 'unstable final replay')
    reconstruct(raw, pins, days)
    pairs = compare_days(previous)
    save(OUT/'pairs.json', pairs)
    save(OUT/'power.json', dict(**measurements[-1], versions=measurements))
    save(OUT/'seal.json', dict(archive_sha256=pins[-1], versions=pins, cmp_exit=0, blind_sha256=BLIND,
                               minimum_off_ms=OFF_NS//1_000_000, replay_sha256=digest(result)))
    atomic_write(OUT/'archive.bin', gzip.compress(raw, mtime=0))
    atomic_write(OUT/'replay.json', result)
    require(any(r['opposite'] for r in pairs) and any(r['move_stop'] for r in pairs), 'coverage gap')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--advance', choices=range(1, len(DAYS)+1), type=int)
    action.add_argument('--verify-published', action='store_true')
    parser.add_argument('--parent')
    args = parser.parse_args()
    if args.verify_published:
        verify_published()
    elif args.advance:
        advance(args.advance, args.parent)
    else:
        run()
