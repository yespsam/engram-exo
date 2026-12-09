"""Off-body software NOR archive for an unchanged EXO1 waveform and an ASEND sidecar."""
import argparse
import errno
import hashlib
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from .active_packet import decode_sidecar, encode_sidecar, unique_json_fields, validate_timestamp
from .cartridge import CAPACITY, HEADER as EXO_HEADER, PAGE, NorBank, atomic_write, decode, encode
from .experiment import synthetic


# The first page commits to the exact manifest bytes. EXO1 remains a separate member.
HEADER = struct.Struct("<4sI32s")
MAGIC = b"ASB0"
FILES = ("waveform.exo", "packets.asend.jsonl", "archive.manifest.json")


def session_manifest(ledger, created_at, wave=None):
    """Bind a single subject/session/model to exact packet bytes and an optional waveform."""
    validate_timestamp(created_at)
    packets = decode_sidecar(ledger)
    identities = {(p["subject_id"], p["session_id"], p["model_version"]) for p in packets}
    if len(identities) != 1:
        raise ValueError("session manifest requires one subject, session and model")
    subject, session, model = identities.pop()
    meta = dict(schema="asend.session.v1", subject_id=subject, session_id=session, model_version=model,
                created_at=created_at, packets_bytes=len(ledger), packets_sha256=hashlib.sha256(ledger).hexdigest())
    if wave is not None:
        meta.update(waveform_bytes=len(wave), waveform_sha256=hashlib.sha256(wave).hexdigest())
    return meta


def manifest_bytes(wave, ledger, created_at=None):
    manifest = dict(schema="asend.bank.v0", waveform_bytes=len(wave), packets_bytes=len(ledger),
                    waveform_sha256=hashlib.sha256(wave).hexdigest(),
                    packets_sha256=hashlib.sha256(ledger).hexdigest())
    if created_at is not None:
        manifest = session_manifest(ledger, created_at, wave)
    return (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def program_archive(wave, ledger, *, created_at=None):
    manifest = manifest_bytes(wave, ledger, created_at)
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
    if not isinstance(meta, dict) or meta.get("schema") not in ("asend.bank.v0", "asend.session.v1"):
        raise ValueError("invalid ASEND manifest")
    wave_len, ledger_len = meta.get("waveform_bytes"), meta.get("packets_bytes")
    if not all(type(n) is int and n > 0 for n in (wave_len, ledger_len)):
        raise ValueError("invalid manifest member lengths")
    split = start + wave_len
    end = split + ledger_len
    if end > CAPACITY or image[end:] != b"\xff" * (CAPACITY - end):
        raise ValueError("invalid ASEND occupied extent or erased tail")
    wave, ledger = image[start:split], image[split:end]
    created_at = None
    if meta["schema"] == "asend.session.v1":
        created_at = meta.get("created_at")
        validate_timestamp(created_at)
    if manifest_bytes(wave, ledger, created_at) != manifest:
        raise ValueError("archive member or manifest checksum differs")
    decode(wave)
    decode_sidecar(ledger)
    return wave, ledger, manifest


def verify_packets(image, *, sidecar=None, manifest=None):
    """Verify a packed bank or an EXO1 recording and its detached companions."""
    if image.startswith(MAGIC):
        wave, ledger, committed = read_archive(image)
        if sidecar is not None and sidecar != ledger:
            raise ValueError("supplied sidecar differs from the bank")
        if manifest is not None and manifest != committed:
            raise ValueError("supplied manifest differs from the bank")
        manifest = committed
        meta = json.loads(manifest)
        layout = "ASB0"
    elif image.startswith(b"EXO1"):
        if sidecar is None or manifest is None:
            raise ValueError("EXO1 packet verification requires both --sidecar and --manifest")
        wave = image
        if len(image) == CAPACITY:
            payload_bytes = EXO_HEADER.unpack_from(image)[7]
            end = EXO_HEADER.size + payload_bytes
            if end > CAPACITY or image[end:] != b"\xff" * (CAPACITY - end):
                raise ValueError("invalid EXO1 extent or erased tail")
            wave = image[:end]
        decode(wave)
        ledger = sidecar
        meta = json.loads(manifest.decode("utf-8"), object_pairs_hook=unique_json_fields)
        if not isinstance(meta, dict) or meta.get("schema") not in ("asend.bank.v0", "asend.session.v1"):
            raise ValueError("invalid detached manifest schema")
        stamp = None
        if meta["schema"] == "asend.session.v1":
            stamp = meta.get("created_at")
            validate_timestamp(stamp)
        canonical = (json.dumps(meta, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
        if manifest_bytes(wave, ledger, stamp) != canonical:
            raise ValueError("detached manifest fields or member hashes differ")
        layout = "EXO1"
    else:
        raise ValueError("unrecognized image magic")
    return dict(verified=True, layout=layout, packet_count=len(decode_sidecar(ledger)),
                manifest_schema=meta["schema"], manifest_sha256=hashlib.sha256(manifest).hexdigest(),
                waveform_sha256=meta["waveform_sha256"], packets_sha256=meta["packets_sha256"])


def write_members(destination, members, *, names=FILES):
    """Publish a complete set by renaming one directory; identical retries may share it."""
    if (len(members) != len(names) or len(names) != len(set(names))
            or any(not name or name in (".", "..") or Path(name).name != name for name in names)):
        raise ValueError("invalid archive member count or names")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / "archive"
        staged.mkdir()
        for name, data in zip(names, members):
            atomic_write(staged / name, data)
        try:
            staged.rename(destination)
        except OSError as exc:
            if exc.errno not in (errno.EEXIST, errno.ENOTEMPTY):
                raise
            if (set(p.name for p in destination.iterdir()) != set(names)
                    or any((destination / name).read_bytes() != data for name, data in zip(names, members))):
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
    writer.add_argument("--created-at", help="use a session manifest timestamp in UTC")
    reader = cmds.add_parser("read", help="extract a verified bank to a new or identical directory")
    reader.add_argument("image", type=Path)
    reader.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "write":
            if args.out.resolve() in (args.waveform.resolve(), args.sidecar.resolve()):
                raise ValueError("choose a separate bank output")
            image = program_archive(args.waveform.read_bytes(), args.sidecar.read_bytes(), created_at=args.created_at)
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
