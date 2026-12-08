"""Read only the required records of immutable, versioned OpenNeuro bipolar EDFs."""
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import quote

import numpy as np

from tools.fr_order import REV, git


ANNEX_REV = "3d0d0814555aa7db55a1ac0b60b674a57c43be82"


class Unusable(ValueError):
    """A data-quality exclusion; acquisition or integrity failures must propagate."""


def blob_index(repo, revision):
    lines = git(repo, "ls-tree", "-r", revision).decode().splitlines()
    return {path: header.split()[2] for header, path in (line.split("\t", 1) for line in lines)}


def raw_spec(repo, index, version_index, path, dataset="ds004789"):
    key = git(repo, "cat-file", "blob", index[path]).decode().strip().split("/")[-1]
    match = re.fullmatch(r"(SHA256E|MD5E)-s(\d+)--([a-f0-9]+)\.(edf|bdf)", key)
    if not match or not path.endswith("."+match[4]):
        raise ValueError("Unrecognized pinned annex key")
    lines = git(repo, "cat-file", "blob", version_index[key + ".log.rmet"]).decode().splitlines()
    versions = [m[1] for line in lines for m in re.finditer(r"\+([^\s#]+)#([^\s]+)", line)
                if m[2] == dataset + "/" + path]
    if not versions:
        raise ValueError("Annex key has no versioned source in " + dataset)
    spec = dict(path=path, size=int(match[2]), annex=key, version=versions[-1])
    if dataset != "ds004789":  # Preserve historical FR1 receipt hashes.
        spec["dataset"] = dataset
    return spec


class RangeReader:
    def __init__(self, spec, cache):
        self.spec = spec
        self.folder = cache / spec["annex"]
        self.folder.mkdir(parents=True, exist_ok=True)
        self.parts = {}

    def read(self, start, stop):
        spec = self.spec
        if not 0 <= start < stop <= spec["size"]:
            raise Unusable("window_outside_edf")
        name = f"{start}-{stop - 1}"
        path = self.folder / name
        receipt = self.folder / (name + ".json")
        if not (path.is_file() and receipt.is_file()):
            url = ("https://s3.amazonaws.com/openneuro.org/" + spec.get("dataset", "ds004789") +
                   "/" + quote(spec["path"]) +
                   "?versionId=" + quote(spec["version"], safe="") + "&exo_fr_bytes=" + name)
            with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
                body, header = Path(tmp) / "body", Path(tmp) / "headers"
                subprocess.run(["curl", "-fsSL", "--retry", "4", "--retry-all-errors",
                                "--max-time", "45", "--connect-timeout", "10", "--range", name,
                                "--dump-header", str(header), "--output", str(body), url], check=True)
                meta = dict(line.lower().split(": ", 1) for line in header.read_text().splitlines() if ": " in line)
                version_lines = [line.split(":", 1)[1].strip() for line in header.read_text().splitlines()
                                 if line.lower().startswith("x-amz-version-id:")]
                if (meta.get("content-range") != f"bytes {name}/{spec['size']}"
                        or version_lines[-1:] != [spec["version"]] or body.stat().st_size != stop-start):
                    raise ValueError("Object version, length or Content-Range mismatch")
                info = {"version": spec["version"], "sha256": hashlib.sha256(body.read_bytes()).hexdigest()}
                record = Path(tmp) / "receipt"
                record.write_text(json.dumps(info))
                body.replace(path)
                record.replace(receipt)
        data = path.read_bytes()
        info = json.loads(receipt.read_text())
        actual = hashlib.sha256(data).hexdigest()
        if (len(data) != stop-start or info["version"] != spec["version"] or actual != info["sha256"]):
            raise ValueError("Cached EDF range does not match its receipt")
        self.parts[name] = actual
        return data


class EpochReader:
    def __init__(self, source, channels, fs):
        self.source = source
        head = source.read(0, min(65536, source.spec["size"]))
        if head[:8].strip() != b"0" or b"EDF+D" in head[192:236]:
            raise Unusable("unsupported_edf")
        self.header = int(head[184:192])
        count = int(head[252:256])
        self.records = int(head[236:244])
        duration = float(head[244:252])
        if self.header != 256*(1+count) or duration <= 0:
            raise ValueError("Malformed EDF header")
        if self.header > len(head):
            head = source.read(0, self.header)
        pos = 256
        fields = []
        for width in (16,80,8,8,8,8,8,80,8,32):
            fields.append([head[pos+i*width:pos+(i+1)*width].decode("latin1").strip() for i in range(count)])
            pos += width*count
        labels = fields[0]
        sizes = np.array([int(v) for v in fields[8]])
        self.stride = int(sizes.sum())
        if self.header + 2*self.stride*self.records != source.spec["size"]:
            raise ValueError("EDF records do not match annex object size")
        leads = [i for i, name in enumerate(labels) if name in channels and labels.count(name) == 1
                 and abs(sizes[i]/duration - fs) <= .001 and abs(channels[name] - fs) <= .001]
        if len(leads) < 4 or fs < 200:
            raise Unusable("insufficient_matching_electrodes_or_rate")
        self.width = int(sizes[leads[0]])
        offsets = np.cumsum(sizes)-sizes
        self.slice_cols = np.array([np.arange(offsets[i], offsets[i]+self.width) for i in leads])
        self.low = np.array([int(fields[5][i]) for i in leads])
        self.high = np.array([int(fields[6][i]) for i in leads])
        self.labels = [labels[i] for i in leads]

    def windows(self, start_a, start_b, length):
        lo, hi = min(start_a,start_b), max(start_a,start_b)+length
        if lo < 0 or hi > self.records*self.width:
            raise Unusable("window_outside_edf")
        first, last = lo//self.width, (hi-1)//self.width + 1
        byte0 = self.header + 2*self.stride*first
        data = self.source.read(byte0, self.header+2*self.stride*last)
        records = np.frombuffer(data, dtype="<i2").reshape(last-first, self.stride)
        sample_data = records[:,self.slice_cols].transpose(1,0,2).reshape(len(self.labels),-1)
        def window(start):
            offset = start - first*self.width
            return sample_data[:,offset:offset+length]
        return window(start_a), window(start_b)
