"""Portable per-participant storage for the fixed 8-channel spatial-recall window."""
import hashlib
import io
import json
import struct
import zipfile

import numpy as np

from engram.cartridge import CAPACITY, PAGE, NorBank
from tools.spatial_recall import CHANNELS

METHODS = ("raw", "deflate", "shuffle-deflate", "float16-deflate")
LENGTH = struct.Struct("<I")
SAMPLES = 200


def zip_entry(archive, name, data, compression=zipfile.ZIP_STORED):
    # Fixed ZIP metadata makes the same input reproducible across reruns.
    item = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
    archive.writestr(item, data, compress_type=compression, compresslevel=6)


def encode(wave, indices, subject, source_sha, method):
    if method not in METHODS:
        raise ValueError("Unknown archive method")
    wave = np.asarray(wave)
    if wave.dtype.kind != "f" or wave.dtype.itemsize != 8 or not np.isfinite(wave).all():
        raise ValueError("Expected finite original float64 samples")
    if wave.shape != (len(indices), 8, SAMPLES) or not 0 < len(indices) <= 120:
        raise ValueError("Waveform dimensions differ from the trial list")
    if not np.issubdtype(np.asarray(indices).dtype, np.integer) or np.min(indices) < 0 or len(set(indices)) != len(indices):
        raise ValueError("Invalid source trial indices")
    original = np.ascontiguousarray(wave, dtype="<f8").tobytes()
    payload = original
    if method == "shuffle-deflate":
        payload = np.frombuffer(original, np.uint8).reshape(-1, 8).T.tobytes()
    elif method == "float16-deflate":
        with np.errstate(over="ignore"):
            reduced = wave.astype("<f2")
        if not np.isfinite(reduced).all():
            raise ValueError("Sample outside the finite float16 range")
        payload = reduced.tobytes()
    meta = dict(schema="spatial-wave-1", method=method, subject=int(subject), dataset="Sutterer 2019 experiment 1",
                source_file_sha256=source_sha, source_trial_zero_based=[int(i) for i in indices],
                channels=CHANNELS[:8], sample_rate_hz=250, start_ms_relative_to_cue=400,
                samples_per_channel=SAMPLES, units="uV", original_f64le_sha256=hashlib.sha256(original).hexdigest())
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        zip_entry(z, "metadata.json", json.dumps(meta, separators=(",", ":")).encode())
        compression = zipfile.ZIP_STORED if method == "raw" else zipfile.ZIP_DEFLATED
        zip_entry(z, "samples.bin", payload, compression)
    return buffer.getvalue()


def decode(blob):
    if not 0 < len(blob) <= CAPACITY - LENGTH.size:
        raise ValueError("Invalid archive length")
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if z.namelist() != ["metadata.json", "samples.bin"] or z.getinfo("metadata.json").file_size > 65536:
            raise ValueError("Unexpected archive layout")
        m = json.loads(z.read("metadata.json"))
        method = m["method"]
        if (m["schema"], m["channels"], m["sample_rate_hz"], m["start_ms_relative_to_cue"],
            m["samples_per_channel"], m["units"]) != ("spatial-wave-1", CHANNELS[:8], 250, 400, 200, "uV") or method not in METHODS:
            raise ValueError("Unsupported spatial window")
        ids = m["source_trial_zero_based"]
        if (not isinstance(ids, list) or not 0 < len(ids) <= 120 or
                any(type(i) is not int or i < 0 for i in ids) or len(set(ids)) != len(ids)):
            raise ValueError("Invalid source trial list")
        dtype = np.dtype("<f2" if method == "float16-deflate" else "<f8")
        if z.getinfo("samples.bin").file_size != len(ids) * 8 * SAMPLES * dtype.itemsize:
            raise ValueError("Trial list and payload dimensions differ")
        data = z.read("samples.bin")
    if method == "shuffle-deflate":
        data = np.frombuffer(data, np.uint8).reshape(8, -1).T.tobytes()
    if method != "float16-deflate" and hashlib.sha256(data).hexdigest() != m["original_f64le_sha256"]:
        raise ValueError("Original waveform checksum mismatch")
    wave = np.frombuffer(data, dtype).astype("<f8", copy=False).reshape(len(ids), 8, SAMPLES)
    if not np.isfinite(wave).all():
        raise ValueError("Non-finite archived samples")
    return m, wave


def program_nor(blob):
    image = LENGTH.pack(len(blob)) + blob
    if len(image) > CAPACITY:
        raise ValueError("Archive exceeds a 2 MiB bank")
    bank = NorBank()
    for address in range(0, len(image), PAGE):
        bank.program(address, image[address:address + PAGE])
    return bank.data


def read_nor(image):
    if len(image) != CAPACITY:
        raise ValueError("Expected one complete NOR bank")
    size, = LENGTH.unpack_from(image)
    if not 0 < size <= CAPACITY - LENGTH.size:
        raise ValueError("Read back an invalid length")
    return bytes(image[LENGTH.size:LENGTH.size + size])


def nor_roundtrip(blob):
    restored = read_nor(program_nor(blob))
    if restored != blob:
        raise ValueError("NOR readback differs from programmed archive")
    return restored
