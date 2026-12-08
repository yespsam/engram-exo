"""Off-body software NOR archive for an unchanged EXO1 waveform and an ASEND sidecar."""
import argparse
import errno
import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from .active_packet import decode_sidecar, encode_sidecar
from .cartridge import CAPACITY, PAGE, NorBank, atomic_write, decode, encode
from .experiment import synthetic


# The first page commits to the exact manifest bytes. EXO1 remains a separate member.
HEADER = struct.Struct("<4sI32s")
MAGIC = b"ASB0"
FILES = ("waveform.exo", "packets.asend.jsonl", "archive.manifest.json")


def manifest_bytes(wave, ledger):
    manifest = dict(schema="asend.bank.v0", waveform_bytes=len(wave), packets_bytes=len(ledger),
                    waveform_sha256=hashlib.sha256(wave).hexdigest(),
                    packets_sha256=hashlib.sha256(ledger).hexdigest())
    return (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def program_archive(wave, ledger):
    manifest = manifest_bytes(wave, ledger)
    if PAGE + len(manifest) + len(wave) + len(ledger) > CAPACITY:
        raise ValueError("ASEND archive exceeds one 2 MiB bank")
    decode(wave)
    decode_sidecar(ledger)
    body = manifest + wave + ledger
    bank = NorBank()
    for offset in range(0, len(body), PAGE):
        bank.program(PAGE + offset, body[offset:offset + PAGE])
    bank.program(0, HEADER.pack(MAGIC, len(manifest), hashlib.sha256(manifest).digest()))
    image = bytes(bank.data)
    if read_archive(image) != (wave, ledger, manifest):
        raise ValueError("software NOR readback differs from source")
    return image


def read_archive(image):
    if len(image) != CAPACITY:
        raise ValueError("expected one complete ASEND NOR bank")
    magic, length, digest = HEADER.unpack_from(image)
    if (magic != MAGIC or not 0 < length <= CAPACITY - PAGE
            or image[HEADER.size:PAGE] != b"\xff" * (PAGE - HEADER.size)):
        raise ValueError("invalid ASEND commit page")
    start = PAGE + length
    manifest = image[PAGE:start]
    if hashlib.sha256(manifest).digest() != digest:
        raise ValueError("manifest checksum differs")
    meta = json.loads(manifest)
    if not isinstance(meta, dict) or meta.get("schema") != "asend.bank.v0":
        raise ValueError("invalid ASEND manifest")
    wave_len, ledger_len = meta.get("waveform_bytes"), meta.get("packets_bytes")
    if not all(type(n) is int and n > 0 for n in (wave_len, ledger_len)):
        raise ValueError("invalid manifest member lengths")
    split = start + wave_len
    end = split + ledger_len
    if end > CAPACITY or image[end:] != b"\xff" * (CAPACITY - end):
        raise ValueError("invalid ASEND occupied extent or erased tail")
    wave, ledger = image[start:split], image[split:end]
    if manifest_bytes(wave, ledger) != manifest:
        raise ValueError("archive member or manifest checksum differs")
    decode(wave)
    decode_sidecar(ledger)
    return wave, ledger, manifest


def write_members(destination, members):
    """Publish all three files by renaming one directory; identical retries may share it."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "archive"
        staged.mkdir()
        for name, data in zip(FILES, members):
            atomic_write(staged / name, data)
        try:
            staged.rename(destination)
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            if (set(p.name for p in destination.iterdir()) != set(FILES)
                    or any((destination / name).read_bytes() != data for name, data in zip(FILES, members))):
                raise ValueError("destination already contains a different archive") from exc


def fixture():
    wave = encode(synthetic())
    packets = [dict(schema="asend.v0", subject_id="synthetic", session_id="bench-v0", trial_id=str(i),
                    source="synthetic_fixture", model_version="archive-fixture-v0",
                    timestamp_utc="2000-01-01T00:00:00Z", confidence=None,
                    intent_label=label, delivery_status=status)
               for i, (label, status) in enumerate((("right", "delivered"), ("left", "delivered"),
                                                     ("unknown", "retry"), ("unknown", "unknown")), 1)]
    ledger = encode_sidecar(packets)
    return wave, ledger, manifest_bytes(wave, ledger)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="action", required=True)
    cmds.add_parser("fixture", help="write deterministic synthetic inputs").add_argument("out", type=Path)
    writer = cmds.add_parser("write", help="publish a verified software bank using atomic replacement")
    writer.add_argument("waveform", type=Path)
    writer.add_argument("sidecar", type=Path)
    writer.add_argument("out", type=Path)
    reader = cmds.add_parser("read", help="extract a verified bank to a new or identical directory")
    reader.add_argument("image", type=Path)
    reader.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "write":
            if args.out.resolve() in (args.waveform.resolve(), args.sidecar.resolve()):
                raise ValueError("choose a separate bank output")
            image = program_archive(args.waveform.read_bytes(), args.sidecar.read_bytes())
            atomic_write(args.out, image)
        else:
            if args.action == "fixture":
                members = fixture()
            else:
                with args.image.open("rb") as src:
                    members = read_archive(src.read(CAPACITY + 1))
            write_members(args.out, members)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"packet-bank: {exc}\n")


if __name__ == "__main__":
    main()
