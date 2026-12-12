"""sam's two-version software store. The host checkpoint is outside the SPI power domain."""
from pathlib import Path
import json
import subprocess
import sys
from tempfile import TemporaryDirectory

from chip import spi
from engram.cartridge import CAPACITY, atomic_write
from tools.simulated_nor_bench import (compare, digest, disconnect, file_spi, fresh_bank,
                                      require, restore, save, succeeded)

ROOT = Path(__file__).resolve().parents[1]
PINS = ('d7390a08d996a5841ade05ed5ece7cdac28e93f185dcdaa79e9cdccefbc16cb4',
        '0a21117ec616474c904ac34243afde47633d4a77bb6f841024fa625786f0e4c0')


def manifest(version):
    require(type(version) is int and version in (1, 2), 'invalid generation')
    return dict(version=version, committed=[dict(slot=i+1, sha256=h) for i,h in enumerate(PINS[:version])])


def active(host):
    # Trusted generation and content digest. A stale or damaged manifest cannot choose a subset.
    head = json.loads((host/'head.json').read_bytes())
    version = head['version']
    raw = (host/'current.json').read_bytes()
    require(digest(raw) == head['sha256'] and json.loads(raw) == manifest(version), 'bad checkpoint')
    return version


def decode(images):
    """The existing robot receives only committed bytes and the corresponding full pins."""
    with TemporaryDirectory() as tmp:
        for slot, image in enumerate(images, 1):
            if image is not None:
                atomic_write(Path(tmp)/f'{slot}.nor', image)
        if len(images) == 1:
            cmd = [ROOT/'tools/robot_cold_replay.mjs', '1.nor', PINS[0]]
        else:
            require(len(images) == 2, 'wrong slot count')
            cmd = [ROOT/'tools/robot_banks_cold.mjs', *PINS]
        return subprocess.run(['node', *cmd], cwd=tmp, capture_output=True)


def publish(host, images):
    version = len(images)
    entry = manifest(version)
    if version == 1:
        require(not (host/'head.json').exists() and not (host/'current.json').exists(), 'already initialized')
    else:
        require(active(host) == 1, 'not appending')
    succeeded(decode(images))
    for i, image in enumerate(images, 1):
        backup = host/f'backup-{i}.nor'
        if i == version:
            atomic_write(backup, image)
        require(backup.read_bytes() == image and digest(image) == PINS[i-1], 'unverified backup')
    # If interrupted between replacements the two files disagree and no version is readable.
    save(host/'current.json', entry)
    save(host/'head.json', dict(version=version, sha256=digest((host/'current.json').read_bytes())))


def boot(host, cold):
    version = active(host)
    images = []
    for i in range(1,version+1):
        path = cold/f'{i}.nor'
        images.append(path.read_bytes() if path.exists() else None)
    return decode(images)


def cycle(a,b):
    first = disconnect(a)
    second = disconnect(b)
    right = restore(b,second)
    return [restore(a,first),right]


def cycle_files(banks):
    with spi.file_chip(banks[0],False) as a, spi.file_chip(banks[1],False) as b:
        return cycle(a,b)


def cold_read(banks, dest):
    dest.mkdir()
    for i, bank in enumerate(banks,1):
        if bank.exists():
            succeeded(file_spi('read', dest/f'{i}.nor', bank))


def verified_bytes(path, pin):
    if not path.exists():
        return False
    data = path.read_bytes()
    return len(data) == CAPACITY and digest(data) == pin


def repair(host, banks, work):
    """Rebuild a single bad file bank on a fresh medium. Never overwrite the damaged copy."""
    require(active(host) == 2 and len(banks) == 2, 'no committed pair')
    backups = [host/f'backup-{i}.nor' for i in (1,2)]
    require(all(verified_bytes(b,p) for b,p in zip(backups,PINS)), 'backup unavailable')
    bad = [i for i,b in enumerate(banks) if not verified_bytes(b,PINS[i])]
    require(len(bad) == 1, 'expected exactly one failed slot')
    i = bad[0]
    replacement = fresh_bank(work, 'replacement')
    succeeded(file_spi('check-blank',None,replacement))
    succeeded(file_spi('write',backups[i],replacement))
    fixed = list(banks)
    fixed[i] = replacement
    powers = cycle_files(fixed)
    cold = work/'repaired'
    cold_read(fixed,cold)
    comparisons = [compare(b,cold/f'{n}.nor',0) for n,b in enumerate(backups,1)]
    require(active(host) == 2, 'generation changed')
    return dict(replaced=i+1, power=powers, cmp=comparisons), cold


if __name__ == '__main__':
    try:
        result = boot(Path(sys.argv[1]),Path(sys.argv[2]))
    except (OSError, ValueError, TypeError, KeyError):
        sys.exit('checkpoint')
    if result.returncode:
        sys.exit(result.stderr.decode().strip() or 'integrity')
    sys.stdout.buffer.write(result.stdout)
