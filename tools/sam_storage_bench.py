"""Collect the registered sam storage runs. No scoring and no access to reference replays."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import argparse
import gzip
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from chip import spi
from engram.cartridge import PAGE, atomic_write
from tools.sam_store import (PINS, ROOT, active, cold_read, cycle, cycle_files, publish, repair)
from tools.simulated_nor_bench import (ERASED, command, digest, file_spi, fresh_bank,
                                      module, require, save, succeeded)

OUT = ROOT/'build/sam-storage'
CASES = ROOT/'site/robot/cases'
SEED = 'sam-20261212-v1'


def inputs():
    images = [gzip.decompress((CASES/name/'archive.bin').read_bytes()) for name in ('days','banks')]
    require(tuple(map(digest,images)) == PINS, 'input changed')
    return images


def schedule(target):
    pages = [i for i in range(PAGE,len(target),PAGE) if target[i:i+PAGE] != ERASED and i != 318720]
    return sorted(pages,key=lambda addr: digest(f'{SEED}:{addr}'.encode()))[:100]


def writer(folder, address, when):
    # Interrupt the actual driver, not a precomputed prefix of the intended image.
    banks = [folder/'one.spi',folder/'two.spi']
    with spi.file_chip(banks[0],False) as a, spi.file_chip(banks[1],True) as b:
        programs, reads = [], []

        def transfer(request):
            answer = b.transfer(request)
            op = request[0]
            if op == 2:
                programs.append(int.from_bytes(request[1:4],'big'))
            elif op == 3 and len(request) == PAGE+4:
                reads.append(int.from_bytes(request[1:4],'big'))
            hit = (when == 'before_poll' and op == 2) or (when == 'busy' and op == 5 and answer[1] & 1)
            if hit and programs and programs[-1] == address:
                power = cycle(a,b)
                save(folder/'cut.json',dict(power=power, verified=reads, programs=programs,
                                            status=answer[1] if op == 5 else None))
                raise OSError('sam simulated interruption')
            return answer

        @contextmanager
        def adapter(path,writing):
            require(writing and path == banks[1], 'unexpected device')
            yield transfer

        spi.main(['write',str(folder/'target.nor'),'--file-bank',str(banks[1])],file_adapter=adapter)


def readout(host,cold):
    p = module('tools.sam_store',host,cold)
    return dict(exit=p.returncode, stdout_bytes=len(p.stdout), error=p.stderr.decode().strip(),
                replay=digest(p.stdout) if p.stdout else None)


def setup(folder,images):
    host = folder/'host'
    publish(host,images[:1])
    atomic_write(folder/'one.spi',images[0])
    atomic_write(folder/'target.nor',images[1])
    return host


def attempt(folder, host, images, tag, address, when):
    work = folder/tag
    work.mkdir()
    # Reuse the same immutable first bank over the consecutive attempts.
    (work/'one.spi').symlink_to(folder/'one.spi')
    (work/'target.nor').symlink_to(folder/'target.nor')
    banks = [work/'one.spi',fresh_bank(work,'two')]
    succeeded(file_spi('check-blank',None,banks[1]))
    info = dict(case=tag, address=address, when=when)
    if when in ('busy','before_poll'):
        proc = module('tools.sam_storage_bench','inject',work,address,when)
        cut = json.loads((work/'cut.json').read_bytes())
        info.update(power=cut['power'], verified=len(cut['verified']), status=cut['status'],
                    order_ok=cut['programs'] == cut['verified']+[address])
    else:
        proc = file_spi('write',work/'target.nor',banks[1])
        info.update(power=cycle_files(banks))
    info.update(writer_exit=proc.returncode, writer_stdout=len(proc.stdout), writer_error=proc.stderr.decode().strip())
    cold = work/'cold'
    cold_read(banks,cold)
    paths = [cold/'1.nor',cold/'2.nor']
    actual = [p.read_bytes() for p in paths]
    comparisons = [command('cmp',source,path).returncode for source,path in
                   zip([work/'one.spi',work/'target.nor'],paths)]
    info.update(cmp=comparisons, cold=list(map(digest,actual)), erased=actual[1][:PAGE] == ERASED)
    if when == 'publish':
        require(proc.returncode == 0 and comparisons == [0,0] and actual == images, 'unsafe publication')
        publish(host,actual)
    info.update(version=active(host),robot=readout(host,cold))
    return info


def random_cut(job):
    number,address,images = job
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        host = setup(folder,images)
        return attempt(folder,host,images,f'random-{number:03d}',address,'busy')


def flip(path):
    with path.open('r+b') as f:
        f.seek(4096)
        byte = f.read(1)
        f.seek(4096)
        f.write(bytes([byte[0]^1]))


def fault_cases(folder, host):
    base = folder/'complete/cold'
    for i in (1,2):
        for kind in ('unplug','flip'):
            tag = f'{kind}-{i}'
            work = folder/tag
            work.mkdir()
            files = [work/f'{s}.spi' for s in (1,2)]
            for s,bank in enumerate(files,1):
                if kind == 'unplug' and i == s:
                    continue
                shutil.copyfile(base/f'{s}.nor',bank)
                if kind == 'flip' and i == s:
                    flip(bank)
            cold_read(files,work/'damaged')
            bad = readout(host,work/'damaged')
            row,cold = repair(host,files,work)
            yield dict(case=tag, rejected=bad, robot=readout(host,cold),
                       cold=[digest((cold/f'{s}.nor').read_bytes()) for s in (1,2)], **row)
    for tag in ('bad-backup','bad-manifest','stale-manifest'):
        work = folder/tag
        copy = shutil.copytree(host,work/'host')
        if tag == 'bad-backup':
            flip(copy/'backup-2.nor')
            banks = [base/'1.nor',work/'absent.spi']
            cold_read(banks,work/'cold')
            result = readout(copy,work/'cold')
            try:
                repair(copy,banks,work)
            except ValueError as e:
                yield dict(case=tag, rejected=result, reason=str(e), wrote=(work/'replacement.spi').exists())
            else:
                raise ValueError('bad backup used')
        else:
            if tag == 'bad-manifest':
                raw = bytearray((copy/'current.json').read_bytes())
                raw[0] ^= 1
                atomic_write(copy/'current.json',raw)
            else:
                shutil.copyfile(folder/'previous.json',copy/'current.json')
            yield dict(case=tag,rejected=readout(copy,base))


def consecutive(images):
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        host = setup(folder,images)
        shutil.copyfile(host/'current.json',folder/'previous.json')
        for tag,when in [('commit-start','before_poll'),('commit-half','busy'),
                         ('before-publish','written'),('complete','publish')]:
            yield attempt(folder,host,images,tag,0 if when in ('before_poll','busy') else None,when)
        yield from fault_cases(folder,host)


def collect(jobs,log):
    images = inputs()
    log.parent.mkdir(parents=True,exist_ok=True)
    with log.open('xb') as f:
        def record(row):
            f.write((json.dumps(row,separators=(',',':'),sort_keys=True)+'\n').encode())
            f.flush()
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            tasks = [(i,addr,images) for i,addr in enumerate(schedule(images[1]),1)]
            for i,row in enumerate(pool.map(random_cut,tasks),1):
                record(row)
                if i%10 == 0:
                    print(i,'random interruptions recorded',flush=True)
        for row in consecutive(images):
            record(row)
            print(row['case'],'recorded',flush=True)
    print('Ledger SHA-256',digest(log.read_bytes()))


if __name__ == '__main__':
    if len(sys.argv)==5 and sys.argv[1]=='inject':
        writer(Path(sys.argv[2]),int(sys.argv[3]),sys.argv[4])
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument('--jobs',type=int,default=10,choices=range(1,17))
        parser.add_argument('--log',type=Path,default=OUT/'runs.jsonl')
        args = parser.parse_args()
        collect(args.jobs,args.log)
