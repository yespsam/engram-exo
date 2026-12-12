"""One additional synthetic day. No access to earlier study answers or movements."""
from datetime import date
import gzip
from pathlib import Path
from tempfile import TemporaryDirectory

from engram.packet_bank import read_archive
from tools.paired_recall_page import ROOT
from tools.robot_days_capture import SUBJECT, collect
from tools.robot_demo import digest
from tools.simulated_nor_bench import require, save

OLD = ROOT/'site/robot/cases/days'
PARENT = 'd7390a08d996a5841ade05ed5ece7cdac28e93f185dcdaa79e9cdccefbc16cb4'
OUT = ROOT/'build/robot-banks'
REF = ROOT/'docs/robot-banks'


def first_image():
    raw = gzip.decompress((OLD/'archive.bin').read_bytes())
    require(digest(raw) == PARENT, 'wrong three-day snapshot')
    read_archive(raw)
    return raw


def run():
    first_image()
    OUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=OUT) as tmp:
        # Stage one standalone day. Only the writer knows the destination slot.
        day = collect(Path(tmp), date(2000, 2, 11), 98101, 98201, 98301, number=1, offset=0)
    save(OUT/'blind.json', dict(origin='synthetic', subject=SUBJECT, previous_sha256=PARENT, day=day))


if __name__ == '__main__':
    run()
