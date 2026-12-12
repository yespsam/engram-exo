"""One scheduled outage during software NOR rollover, then a clean slot-2 replacement."""
from contextlib import contextmanager
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from chip import spi
from engram.cartridge import CAPACITY, PAGE, atomic_write
from tools.paired_recall_inputs import load
from tools.paired_recall_page import ROOT
from tools.robot_archive_cases import probe
from tools.robot_banks_capture import first_image
from tools.robot_banks_replay import program_blank, read_pair
from tools.simulated_nor_bench import (ERASED, OFF_NS, compare, digest, disconnect, file_spi, fresh_bank,
                                      module, outcome, require, restore, save, succeeded)

CASES = ROOT/'site/robot/cases'
OUT = ROOT/'build/robot-recovery'
SEAL = CASES/'recovery/seal.json'
PIN = '7a5f694cd49acd090352b39f15a7bcc5e3242a0f238a0cc60622218b85e47e21'


def power_cycle(first, second):
    # The interval on the last chip off / first back on is common to both.
    a = disconnect(first)
    b = disconnect(second)
    right = restore(second, b)
    return [restore(first, a), right]


def inject(work):
    """Run inside the writer child. No file replacement or truncation to mimic a cut."""
    seal = load(SEAL)
    bank = work/'2.spi'
    programs, reads = [], []
    with spi.file_chip(work/'1.spi', False) as first, spi.file_chip(bank, True) as second:
        def transfer(request):
            answer = second.transfer(request)
            op = request[0]
            if op == 2:
                programs.append(int.from_bytes(request[1:4], 'big'))
            elif op == 3 and len(request) == PAGE+4:
                reads.append(int.from_bytes(request[1:4], 'big'))
            elif op == 5 and programs and programs[-1] == seal['cut_address'] and answer[1] & 1:
                powers = power_cycle(first, second)
                save(work/'cut.json', dict(status=answer[1], programs=programs, reads=reads, banks=powers))
                raise OSError('simulated slot 2 power loss during Page Program')
            return answer

        @contextmanager
        def adapter(path, writing):
            require(writing and path == bank, 'unexpected SPI device')
            yield transfer

        spi.main(['write', str(work/'target2.nor'), '--file-bank', str(bank)], file_adapter=adapter)


def cold_read(work, phase, banks, powers, pins):
    images = []
    for i, (bank, power) in enumerate(zip(banks, powers), 1):
        require(power['off_ns'] >= OFF_NS and power['off_transfer_refused'] and
                power['power_on_status'] == 0 and power['power_on_jedec'] == 'EF 40 15', 'power failure')
        cold = work/f'{phase}-{i}.nor'
        succeeded(file_spi('read', cold, bank))
        image = cold.read_bytes()
        match = compare(work/f'target{i}.nor', cold, int(phase == 'pending' and i == 2))
        require(len(image) == CAPACITY and digest(image) == pins[i-1], 'unexpected cold bytes')
        power.update(slot=i, cmp_exit=match, archive_sha256=digest(image))
        images.append(image)
    require(len(images) == 2, 'missing slot')
    return images


def pending(images, seal, *query):
    # Only the two cold snapshots and the pre-write credential exist here.
    with TemporaryDirectory() as tmp:
        for path, raw in zip(['1.nor', '2.nor', 'seal.json'], [*images, seal]):
            if raw is not None:
                atomic_write(Path(tmp)/path, raw)
        return subprocess.run(['node', ROOT/'tools/robot_recovery_cold.mjs', *query],
                              cwd=tmp, capture_output=True)


def refusal(result, reason='integrity', code=1):
    report = outcome(result)
    require(report['exit'] == code and not result.stdout and reason in report['stderr'],
            f'unexpected refusal: {report}')
    return report


def bad_slots(images, reader):
    rejected = {}
    for i, raw in enumerate(images):
        missing, flipped = list(images), list(images)
        missing[i] = None
        flipped[i] = raw[:4096] + bytes([raw[4096] ^ 1]) + raw[4097:]
        rejected[f'missing_{i+1}'] = refusal(reader(missing), 'missing')
        rejected[f'flipped_{i+1}'] = refusal(reader(flipped))
    rejected['swapped'] = refusal(reader(images[::-1]))
    return rejected


def trace(proc, pin, days, name):
    data = succeeded(proc).stdout
    require(digest(data) == pin, 'replay digest mismatch')
    history = json.loads(data)['days']
    require(len(history) == days and all(len(d['trials']) == 12 for d in history), 'wrong day count')
    atomic_write(OUT/f'{name}.json', data)
    moves = sum('move' in r for day in history for r in day['trials'])
    return history, dict(replay_sha256=pin, study_dates=[d['study_date'] for d in history],
                         moves=moves, stops=12*days-moves)


def bench(work):
    receipt = SEAL.read_bytes()
    require(digest(receipt) == PIN, 'pre-write credential changed')
    seal = json.loads(receipt)
    pins = seal['pins']
    first = first_image()
    target = gzip.decompress((CASES/'banks/archive.bin').read_bytes())
    require([digest(first), digest(target)] == pins and seal['minimum_off_ms']*10**6 == OFF_NS,
            'input or timing differs from registration')
    pages = [n for n in range(PAGE, CAPACITY, PAGE) if target[n:n+PAGE] != ERASED]
    middle = len(pages)//2
    cut = pages[middle]
    end = cut + PAGE//2
    expected = (ERASED + target[PAGE:end]).ljust(CAPACITY, b'\xff')
    require(cut == seal['cut_address'] and seal['programmed_in_page'] == PAGE//2 and
            digest(expected) == seal['pending_sha256'], 'wrong registered cut')

    bank1 = work/'1.spi'
    atomic_write(bank1, first)
    bank2 = fresh_bank(work, '2')
    atomic_write(work/'target1.nor', first)
    atomic_write(work/'target2.nor', target)
    succeeded(file_spi('check-blank', None, bank2))
    fault = refusal(module('tools.robot_recovery', 'inject', work), 'simulated slot 2 power loss', 2)
    witness = load(work/'cut.json')
    require(witness['status'] == 3 and witness['programs'] == pages[:middle+1] and
            witness['reads'] == pages[:middle], 'unexpected program or verify order')
    interrupted = cold_read(work, 'pending', [bank1, bank2], witness['banks'],
                            [pins[0], seal['pending_sha256']])
    old, torn = interrupted
    require(torn == expected and old == first, 'wrong partial page or changed old bank')
    rejected = dict(standalone=refusal(probe(torn, digest(torn))),
                    committed_pair=refusal(read_pair(interrupted, pins)))
    before, partial = trace(pending(interrupted, receipt), seal['previous_replay_sha256'], 3, 'pending')
    rejected['fourth_day'] = refusal(pending(interrupted, receipt, '2000-02-11', '雨伞'), 'notFound')
    rejected.update(bad_slots(interrupted, lambda pair: pending(pair, receipt)))
    rejected.update(no_seal=refusal(pending(interrupted, None), 'missing'),
                    altered_seal=refusal(pending(interrupted, receipt.replace(b'appending', b'committed'))),
                    empty=refusal(pending([old, b'\xff'*CAPACITY], receipt)),
                    commit_page=refusal(pending([old, target[:PAGE]+torn[PAGE:]], receipt)))
    occupied = refusal(file_spi('check-blank', None, bank2), 'occupied page', 2)
    atomic_write(OUT/'archive.bin', gzip.compress(torn, mtime=0))

    replacement = fresh_bank(work, 'replacement')
    program_blank(work/'target2.nor', replacement)
    with spi.file_chip(bank1, False) as a, spi.file_chip(replacement, False) as b:
        powers = power_cycle(a, b)
    restored = cold_read(work, 'restored', [bank1, replacement], powers, pins)
    require(bank2.read_bytes() == torn and restored == [first, target], 'recovery changed input')
    after, full = trace(read_pair(restored, pins), seal['replay_sha256'], 4, 'restored')
    require(after[:3] == before and after[-1]['study_date'] == '2000-02-11', 'history changed')
    rejected['complete_as_pending'] = refusal(pending(restored, receipt))
    partial.update(rejected=rejected, check_blank=occupied)
    full.update(rejected=bad_slots(restored, lambda pair: read_pair(pair, pins)))
    save(OUT/'power.json', dict(pending=dict(banks=witness['banks']), restored=dict(banks=powers)))
    save(OUT/'audit.json', dict(source='synthetic', seal_sha256=PIN, writer=fault,
         status_at_cut=witness['status'], verified_pages=middle, cut_address=cut, commit_erased=torn[:PAGE] == ERASED,
         cold_sha256=digest(torn), pending=partial, replacement_blank=True, restored=full))
    print('Pending and restored cold replays verified. Receipts in build/robot-recovery.')


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == 'inject':
        inject(Path(sys.argv[2]))
    else:
        require(len(sys.argv) == 1, 'unexpected arguments')
        OUT.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory() as folder:
            bench(Path(folder))
