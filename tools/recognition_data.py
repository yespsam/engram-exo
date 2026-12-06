"""Align ds005189 recognition trials and cache lossless, versioned EEG range reads."""
import argparse
import configparser
import csv
import hashlib
from http.client import IncompleteRead
import io
import json
import math
import os
import re
import subprocess
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SNAPSHOT = "f7834126a1e81cb7c5f9e867e6ee7d5640a1bc19"
BASE = "https://s3.amazonaws.com/openneuro.org/ds005189/"
LOCK = Path(__file__).with_name("recognition-sources.json")
TASK = {"Search": 10, "Memorization": 20}
OBJECT = {"Target": 1, "Distractor": 2, "New (Lure)": 3}
BEFORE, AFTER = 200, 800  # Samples at 1 kHz. AFTER is exclusive.
N_CHANNELS = 62


def digest(data):
    return hashlib.sha256(data).hexdigest()


def download(url, *, headers=None, interval=None):
    for attempt in range(4):
        try:
            with urlopen(Request(url, headers=headers or {}), timeout=40) as response:
                if interval:
                    start, stop, total = interval
                    if response.status != 206 or response.headers.get("Content-Range") != f"bytes {start}-{stop}/{total}":
                        raise ValueError("Unexpected EEG byte range")
                data = response.read()
                if interval and len(data) != stop - start + 1:
                    raise ValueError("Incomplete EEG byte range")
                return data
        except (URLError, OSError, IncompleteRead):
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def annex(path):
    match = re.fullmatch(r"SHA256E-s(\d+)--([0-9a-f]{64})\.\w+", path.readlink().name)
    if not match:
        raise ValueError(f"Missing snapshot checksum for {path.name}")
    return int(match[1]), match[2]


def metadata(snapshot, cache, rel):
    _, sha = annex(snapshot / rel)
    path = cache / sha
    data = path.read_bytes() if path.exists() else download(BASE + rel.as_posix())
    if digest(data) != sha:
        raise ValueError(f"Snapshot checksum mismatch for {rel}")
    if not path.exists():
        path.write_bytes(data)
    return data.decode("utf-8-sig")


def channels(header):
    config = configparser.ConfigParser(interpolation=None, strict=False)
    config.read_string(header[header.index("[Common Infos]"):].split("[Comment]")[0])
    common = config["Common Infos"]
    if (common["DataOrientation"], common["DataFormat"], int(common["NumberOfChannels"]),
        float(common["SamplingInterval"]), config["Binary Infos"]["BinaryFormat"]) != (
            "MULTIPLEXED", "BINARY", N_CHANNELS, 1000.0, "IEEE_FLOAT_32"):
        raise ValueError("Unsupported BrainVision layout")
    names = []
    for i in range(1, N_CHANNELS + 1):
        name, _, scale, unit, *_ = config["Channel Infos"][f"Ch{i}"].split(",")
        if float(scale) != 1 or unit != "µV" or name in names:
            raise ValueError("Unsupported channel calibration")
        names.append(name)
    return names


def align(rows, marks):
    valid = {t + o for t in TASK.values() for o in OBJECT.values()}
    events = [(int(c), int(p) - 1) for c, p in re.findall(r"^Mk\d+=Stimulus,\s*(\d+),(\d+),", marks, re.M)
              if int(c) in valid]
    if len(rows) != 300 or len(events) != len(rows):
        raise ValueError("Incomplete recognition blocks")
    previous = -1
    targets = []
    for i, (row, (code, sample)) in enumerate(zip(rows, events)):
        block = i // 150 + 1
        if (int(row["task_num"]), int(row["trial_num"])) != (block, i % 150 + 1):
            raise ValueError(f"Behavior trial out of order at {i + 1}")
        if code != TASK[row["task"]] + OBJECT[row["obj_type"]] or sample <= previous:
            raise ValueError(f"Marker mismatch at trial {i + 1}")
        previous = sample
        if row["obj_type"] == "Target":
            conf, label = int(row["conf"]), row["rk_judg"]
            rt = float(row["rt_conf"])
            if not 1 <= conf <= 6 or not math.isfinite(rt) or rt < 0 or (
                    label not in (("Remember", "Know") if conf >= 4 else ("New",))):
                raise ValueError("Inconsistent recognition response")
            targets.append((sample, row))
    if len(targets) != 100:
        raise ValueError("Unexpected number of targets")
    return targets


def inputs(snapshot, cache, sub):
    folder = Path(sub, "eeg")
    stem = f"{sub}_task-SearchSupRecFam_eeg"
    names = channels(metadata(snapshot, cache, folder / (stem + ".vhdr")))
    marks = metadata(snapshot, cache, folder / (stem + ".vmrk"))
    rel = Path(sub, "beh", f"{sub}_task-SearchSupRecFamTest_beh.tsv")
    rows = list(csv.DictReader(io.StringIO((snapshot / rel).read_text()), delimiter="\t"))
    return names, align(rows, marks), folder / (stem + ".eeg")


def fetch_blocks(rel, size, trials, version, workers):
    def fetch(trial):
        sample, _ = trial
        start, stop = (sample - BEFORE) * N_CHANNELS * 4, (sample + AFTER) * N_CHANNELS * 4 - 1
        if not 0 <= start <= stop < size:
            raise ValueError("Epoch out of bounds")
        query = urlencode({"versionId": version, "start": start})
        return download(BASE + rel.as_posix() + "?" + query, headers={"Range": f"bytes={start}-{stop}"},
                        interval=(start, stop, size))

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(fetch, trials))


def prepare(snapshot, cache, sub, source, workers):
    _, trials, rel = inputs(snapshot, cache, sub)
    size, _ = annex(snapshot / rel)
    archive = cache / f"{sub}.zip"
    if archive.exists():
        try:
            if digest(read_archive(archive, trials)) == source["epoch_sha256"]:
                return
        except (ValueError, zipfile.BadZipFile):
            pass  # Rebuild a damaged cache from the pinned input.

    blocks = fetch_blocks(rel, size, trials, source["version"], workers)
    if digest(b"".join(blocks)) != source["epoch_sha256"]:
        raise ValueError(f"Epoch checksum mismatch for {sub}")
    write_archive(archive, trials, blocks)


def write_archive(path, trials, blocks):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            for (sample, _), block in zip(trials, blocks):
                archive.writestr(f"{sample}.f32", block)
        if digest(read_archive(temp, trials)) != digest(b"".join(blocks)):
            raise ValueError("Lossless round-trip failed")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def read_archive(path, trials):
    with zipfile.ZipFile(path) as archive:
        names = [f"{sample}.f32" for sample, _ in trials]
        if archive.namelist() != names:
            raise ValueError("Epoch indices differ from verified stimulus markers")
        blocks = [archive.read(n) for n in names]
    if any(len(b) != (AFTER + BEFORE) * N_CHANNELS * 4 for b in blocks):
        raise ValueError("Invalid EEG block size")
    return b"".join(blocks)


def check_snapshot(snapshot):
    head = subprocess.check_output(["git", "-C", str(snapshot), "rev-parse", "HEAD"], text=True).strip()
    dirty = subprocess.check_output(["git", "-C", str(snapshot), "status", "--porcelain", "-uno"], text=True)
    if head != SNAPSHOT or dirty:
        raise ValueError("Use the clean ds005189 1.0.2 snapshot specified in the protocol")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()
    check_snapshot(args.snapshot)
    args.cache.mkdir(parents=True, exist_ok=True)
    for participant, spec in json.loads(LOCK.read_text()).items():
        prepare(args.snapshot, args.cache, participant, spec, args.workers)
        print(f"{participant} verified", flush=True)
