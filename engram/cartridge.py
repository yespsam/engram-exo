"""EXO1 binary cartridge. Samples are one calibrated EEG derivation in µV."""
from array import array
from dataclasses import dataclass
from pathlib import Path
import math
import os
import struct
import sys
import tempfile
import zlib

from .active_packet import encode_sidecar

HEADER = struct.Struct("<4sBBH6I32s")
EVENT = struct.Struct("<IB3x")
CAPACITY = 2 * 1024 * 1024
PAGE = 256
SOURCES = {0: "synthetic", 1: "recorded"}
CUES = {1: "target", 2: "standard"}


@dataclass
class Recording:
    source: int
    label: str
    rate: int
    samples: array
    events: list


def validate(record):
    if record.source not in SOURCES or not 16 <= record.rate <= 4096:
        raise ValueError("invalid source or sample rate")
    label = record.label.encode("ascii")
    if not label or len(label) > 32 or any(c < 33 or c > 126 for c in label):
        raise ValueError("label must be 1–32 printable, non-space ASCII bytes")
    if not record.samples or record.samples.typecode != "f" or record.samples.itemsize != 4:
        raise ValueError("one or more float32 samples are required")
    size = HEADER.size + len(record.samples) * 4 + len(record.events) * EVENT.size
    if size > CAPACITY:
        raise ValueError("signal exceeds the 2 MiB cartridge")
    if not all(math.isfinite(x) for x in record.samples):
        raise ValueError("non-finite voltage")
    previous = -1
    for index, cue in record.events:
        if not previous < index < len(record.samples) or cue not in CUES:
            raise ValueError("invalid or unordered event")
        previous = index


def encode(record):
    validate(record)
    samples = array("f", record.samples)
    if sys.byteorder != "little":
        samples.byteswap()
    body = samples.tobytes() + b"".join(EVENT.pack(i, cue) for i, cue in record.events)
    fields = (b"EXO1", 1, record.source, HEADER.size, record.rate, len(samples),
              len(record.events), len(body), zlib.crc32(body))
    label = record.label.encode("ascii")
    checksum = zlib.crc32(HEADER.pack(*fields, 0, label))
    return HEADER.pack(*fields, checksum, label) + body


def decode(data):
    if not HEADER.size <= len(data) <= CAPACITY:
        raise ValueError("invalid cartridge length")
    magic, ver, source, size, rate, n, k, length, crc, hcrc, label = HEADER.unpack_from(data)
    check_header = data[:28] + bytes(4) + data[32:64]
    if (magic, ver, size) != (b"EXO1", 1, 64) or zlib.crc32(check_header) != hcrc:
        raise ValueError("invalid header or header checksum")
    if length != 4 * n + EVENT.size * k or len(data) != size + length:
        raise ValueError("invalid payload length")
    body = data[size:]
    if zlib.crc32(body) != crc:
        raise ValueError("invalid payload checksum")
    samples = array("f")
    samples.frombytes(body[:4*n])
    if sys.byteorder != "little":
        samples.byteswap()
    events = []
    for offset in range(4*n, length, EVENT.size):
        if any(body[offset+5:offset+8]):
            raise ValueError("non-zero reserved event bytes")
        events.append(EVENT.unpack_from(body, offset))
    record = Recording(source, label.rstrip(b"\0").decode("ascii"), rate, samples, events)
    validate(record)
    return record


def atomic_write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        name = temp.name
    try:
        with open(name, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write_sidecar(path, packets):
    """Atomically replace a JSON Lines ledger after every receiver packet validates."""
    atomic_write(path, encode_sidecar(packets))


class NorBank:
    """An erased NOR bank. Programming flips bits from 1 to 0 within one page."""
    def __init__(self):
        self.data = bytearray(b"\xff" * CAPACITY)

    def program(self, address, payload):
        end = address + len(payload)
        if not payload or address < 0 or end > CAPACITY or address // PAGE != (end-1) // PAGE:
            raise ValueError("invalid NOR page write")
        if any(old & new != new for old, new in zip(self.data[address:end], payload)):
            raise ValueError("erase required before programming 0 to 1")
        self.data[address:end] = payload


def program_image(data):
    decode(data)
    bank = NorBank()
    for offset in range(0, len(data), PAGE):
        bank.program(offset, data[offset:offset+PAGE])
    if bank.data[:len(data)] != data:
        raise ValueError("readback mismatch")
    return bytes(bank.data)
