"""Plan by serialized ASB0 extent, power-cycle both file SPI banks and replay in isolation."""
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from chip import spi
from engram.active_packet import decode_sidecar, encode_sidecar
from engram.cartridge import CAPACITY, HEADER, PAGE, atomic_write, decode, encode
from engram.packet_bank import manifest_bytes, program_archive, read_archive
from tools.paired_recall_inputs import load
from tools.paired_recall_page import ROOT
from tools.robot_banks_capture import OLD, OUT, PARENT, REF, first_image
from tools.robot_days_replay import check_day, compare_days, daily
from tools.robot_demo import digest
from tools.simulated_nor_bench import (OFF_NS, compare, disconnect, file_spi, fresh_bank,
                                      outcome, require, restore, save, succeeded)

BLIND = 'd9858ffb82045b84e6a520780fcd280727d8ebbc6020a677cb47b905eb641fc4'


def used(wave, packets):
    return PAGE + len(manifest_bytes(wave, packets)) + len(wave) + len(packets)


def place(day_packets, number, offset):
    """Only sample start and sequence are local to a physical file bank."""
    rows = decode_sidecar(day_packets)
    require(len(rows) == 24, 'one complete day required')
    for row in rows[12:]:
        fields = row['notes'].split('|')
        require(row['source'] == 'report_button' and len(fields) == 12 and fields[:2] == ['day1', 'complete'],
                'invalid daily confirmation')
        fields[8:10] = [str(number), str(offset)]
        row['notes'] = '|'.join(fields)
    return encode_sidecar(rows)


def allocate(current, wave, packets, capacity=CAPACITY):
    """Return a new snapshot of the active logical volume or one standalone day on the next."""
    old_wave, prefix, _ = read_archive(current)
    prior, incoming = decode(old_wave), decode(wave)
    rows, fresh = decode_sidecar(prefix), decode_sidecar(packets)
    require(len(rows)%24 == 0 and prior.rate == incoming.rate == 250 and
            not prior.events and not incoming.events and prior.label == incoming.label == 'paired-recall:P8'
            and prior.source == incoming.source == 0,
            'incompatible daily signals')
    require(place(packets, 1, 0) == packets and fresh[0]['subject_id'] == rows[0]['subject_id'],
            'expected an independent input from the same participant')
    single = used(wave, packets)
    require(single <= capacity, 'one day exceeds empty bank')
    combined = prefix + place(packets, len(rows)//24+1, len(prior.samples))
    # EXO1 rejects oversized signals before encoding. For sizing only, count one fixed
    # header and both sample payloads. Manifest SHA-256 strings are fixed-width.
    extent = used(old_wave + wave[HEADER.size:], combined)
    rollover = extent > capacity
    choice = dict(capacity=capacity, before=used(old_wave, prefix), single=single, combined=extent,
                  remaining=capacity-used(old_wave, prefix), rollover=rollover)
    if rollover:
        return choice, program_archive(wave, packets)
    prior.samples.extend(incoming.samples)
    merged = encode(prior)
    require(used(merged, combined) == extent, 'sizing did not match encoding')
    return choice, program_archive(merged, combined)


def fit_control(image):
    # Reconstruct snapshot two and offer the third day again. No new trajectory or signal.
    wave, packets, _ = read_archive(image)
    prior, last = decode(wave), decode(wave)
    lines = packets.splitlines(keepends=True)
    cut = int(decode_sidecar(packets)[-1]['notes'].split('|')[9])
    prior.samples = prior.samples[:cut]
    last.samples = last.samples[cut:]
    old = program_archive(encode(prior), b''.join(lines[:-24]))
    require(digest(old) == load(OLD/'seal.json')['versions'][1], 'bad historical prefix')
    choice, rebuilt = allocate(old, encode(last), place(b''.join(lines[-24:]), 1, 0))
    require(not choice['rollover'] and rebuilt == image, 'a fitting day switched banks')
    return choice


def program_blank(target, bank):
    succeeded(file_spi('check-blank', None, bank))
    succeeded(file_spi('write', target, bank))


def bench(work, first, wave, packets):
    bank1 = work/'1.spi'
    atomic_write(bank1, first)
    before = work/'original.nor'
    succeeded(file_spi('read', before, bank1))
    require(digest(before.read_bytes()) == PARENT, 'first chip mismatch before allocation')
    choice, target = allocate(before.read_bytes(), wave, packets)
    require(choice['rollover'], 'expected capacity shortfall did not occur')
    bank2 = fresh_bank(work, '2')
    second = work/'new.nor'
    atomic_write(second, target)
    pins = [PARENT, digest(target)]
    # The only writer here is a separate CLI process, directed at the new, blank device.
    program_blank(second, bank2)
    require(bank1.read_bytes() == first and bank2.read_bytes() == target, 'write verification failed')
    with spi.file_chip(bank1, False) as a, spi.file_chip(bank2, False) as b:
        require(all(m.transfer([5, 0])[1] == 0 for m in (a, b)), 'busy before supply cut')
        start_a = disconnect(a)
        start_b = disconnect(b)
        # Last off, first back on. Its monotonic timer bounds the common outage from below.
        power_b = restore(b, start_b)
        power_a = restore(a, start_a)
    powers = [power_a, power_b]
    images = []
    for i, (device, expected, power) in enumerate(zip((bank1, bank2), (before, second), powers)):
        require(power['off_ns'] >= OFF_NS and power['off_transfer_refused'] and power['power_on_status'] == 0
                and power['power_on_jedec'] == 'EF 40 15', 'power check failed')
        cold = work/f'cold-{i+1}.nor'
        succeeded(file_spi('read', cold, device))
        raw = cold.read_bytes()
        power.update(slot=i+1, cmp_exit=compare(expected, cold, 0), archive_sha256=digest(raw))
        require(digest(raw) == pins[i], 'cold chip differs from target')
        read_archive(raw)
        images.append(raw)
    require(images[0] == first and read_archive(images[1])[:2] == (wave, packets),
            'old chip changed or incoming day split')
    return images, pins, powers, choice


def read_pair(images, pins):
    with TemporaryDirectory() as tmp:
        for i, image in enumerate(images, 1):
            if image is not None:
                atomic_write(Path(tmp)/f'{i}.nor', image)
        return subprocess.run(['node', ROOT/'tools/robot_banks_cold.mjs', *pins], cwd=tmp, capture_output=True)


def negative_cases(images, pins):
    cases = {'swapped':images[::-1], 'duplicate_first':[images[0]]*2, 'duplicate_second':[images[1]]*2}
    for i in range(2):
        missing = list(images)
        missing[i] = None
        cases[f'missing_{i+1}'] = missing
        damaged = list(images)
        damaged[i] = bytearray(images[i])
        damaged[i][4096] ^= 1
        cases[f'flip_{i+1}'] = damaged
    rejected = {}
    for name, altered in cases.items():
        result = read_pair(altered, pins)
        require(result.returncode == 1 and not result.stdout and
                result.stderr.strip() == (b'missing' if name.startswith('missing') else b'integrity'),
                'bad pair not rejected: '+name)
        rejected[name] = outcome(result)
    return rejected


def run():
    blind = (REF/'blind.json').read_bytes()
    require(digest(blind) == BLIND and blind == (OUT/'blind.json').read_bytes(), 'blind input differs')
    day = json.loads(blind)['day']
    wave, packets = daily(day)
    first = first_image()
    control = fit_control(first)
    with TemporaryDirectory(dir=OUT) as tmp:
        images, pins, powers, choice = bench(Path(tmp), first, wave, packets)
    replay = succeeded(read_pair(images, pins)).stdout
    require(succeeded(read_pair(images, pins)).stdout == replay, 'nondeterministic pair')
    result = json.loads(replay)
    old = (ROOT/'docs/robot-days/replay.json').read_bytes()
    require(digest(old) == load(OLD/'seal.json')['replay_sha256'] and
            len(result['days']) == 4 and result['days'][:3] == json.loads(old)['days'],
            'earlier replay changed')
    check_day(day, result['days'][-1])
    require([b['used_bytes'] for b in result['banks']] == [choice['before'], choice['single']],
            'planned and measured extents differ')
    pairs = [r for r in compare_days(result['days']) if r['dates'][-1] == day['study_date']]
    save(OUT/'audit.json', dict(origin='synthetic', fit_control=control, allocation=choice,
         cross_bank=pairs, rejected=negative_cases(images, pins)))
    save(OUT/'power.json', dict(banks=powers))
    save(OUT/'seal.json', dict(pins=pins, minimum_off_ms=OFF_NS//1_000_000, blind_sha256=BLIND,
                               replay_sha256=digest(replay)))
    atomic_write(OUT/'replay.json', replay)
    atomic_write(OUT/'archive.bin', gzip.compress(images[1], mtime=0))
    print('synthetic', choice, 'off ns:', [p['off_ns'] for p in powers], 'cmp:', [p['cmp_exit'] for p in powers])


if __name__ == '__main__':
    run()
