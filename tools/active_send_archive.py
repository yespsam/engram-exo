"""Archive blind receiver predictions, cold-read the bank and check a one-bit corruption."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from engram.active_packet import decode_sidecar, encode_sidecar, unique_json_fields
from engram.cartridge import SOURCES, atomic_write, decode
from engram.packet_bank import FILES, manifest_bytes, write_members
from engram.paired_packets import MODELS, paired_sidecar


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load_object(raw):
    obj = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_json_fields)
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    return obj


def export(blind, subject, session, stamp, policy):
    if "protocol" in blind:
        if not isinstance(blind.get("trials"), list) or any(not isinstance(r, dict) for r in blind["trials"]):
            raise ValueError("invalid paired trial list")
        if session is not None and session != blind.get("session"):
            raise ValueError("session differs from the paired blind input")
        return "paired", paired_sidecar(blind, subject, stamp, policy or "agreement")
    if not session or policy is not None:
        raise ValueError("active-send requires --session-id; --policy applies to paired predictions")
    from tools.active_send import export_packets
    return "active-send", encode_sidecar(export_packets(blind, subject, session, stamp))


def child(module, *args, check=True):
    result = subprocess.run([sys.executable, "-m", module, *map(str, args)], capture_output=True)
    if check and result.returncode:
        raise ValueError(f"{module} failed: {result.stderr.decode(errors='replace').strip()}")
    return result


def verify_damage(directory, image, ledger):
    # Keep JSON and the date valid. Flip one bit of the seconds units digit (00–59).
    field = b'"timestamp_utc":"'
    index = ledger.index(field) + len(field) + 18
    offset = image.rindex(ledger) + index
    changed = bytearray(image)
    changed[offset] ^= 1
    damaged = directory / "damaged.nor"
    damaged.write_bytes(changed)
    dest = directory / "damaged-read"
    check = child("engram", "packet-verify", damaged, check=False)
    read = child("engram.packet_bank", "read", damaged, dest, check=False)
    for result in (check, read):
        if result.returncode != 2 or result.stdout or b"checksum differs" not in result.stderr:
            raise ValueError("damaged member did not fail its checksum before output")
    if dest.exists():
        raise ValueError("damaged bank produced an output directory")
    return dict(byte_offset=offset, xor_mask=1, verify_exit=check.returncode, extract_exit=read.returncode,
                stdout_bytes=0, extraction_created=False)


def archive(args):
    inputs = [args.predictions, args.waveform] + ([args.receipt] if args.receipt else [])
    if args.output.resolve() in {p.resolve() for p in inputs}:
        raise ValueError("choose a separate summary output")
    raw = args.predictions.read_bytes()
    kind, ledger = export(load_object(raw), args.subject_id, args.session_id, args.timestamp_utc, args.policy)
    expected = decode_sidecar(ledger)
    wave = args.waveform.read_bytes()
    recording = decode(wave)
    manifest = manifest_bytes(wave, ledger, args.timestamp_utc)
    pins = dict(predictions_sha256=sha(raw), packets_sha256=sha(ledger))
    receipt_hash = None
    if args.receipt:
        receipt_raw = args.receipt.read_bytes()
        receipt_hash = sha(receipt_raw)
        receipt = load_object(receipt_raw)
        if "files" in receipt:
            if not isinstance(receipt["files"], dict):
                raise ValueError("invalid per-subject receipt")
            receipt = receipt["files"].get(args.subject_id)
        if not isinstance(receipt, dict) or any(receipt.get(k) != v for k, v in pins.items()):
            raise ValueError("previously recorded prediction or packet SHA-256 differs")

    with TemporaryDirectory() as temp:
        scratch = Path(temp)
        # Snapshot inputs once; no key or source-side files are passed to the cold reader.
        wave_path, packet_path = (scratch / name for name in FILES[:2])
        wave_path.write_bytes(wave)
        packet_path.write_bytes(ledger)
        image, bank, cold = (scratch / n for n in ("target.nor", "chip.bin", "cold.nor"))
        child("engram.packet_bank", "write", wave_path, packet_path, image, "--created-at", args.timestamp_utc)
        child("chip.spi", "write", image, "--file-bank", bank)
        child("chip.spi", "read", cold, "--file-bank", bank)
        restored = scratch / "restored"
        child("engram.packet_bank", "read", cold, restored)
        verified = load_object(child("engram", "packet-verify", cold).stdout)
        members = [(restored / name).read_bytes() for name in FILES]
        recovered = decode_sidecar(members[1])
        bank_bytes = cold.read_bytes()
        if (bank_bytes != image.read_bytes() or recovered != expected or members != [wave, ledger, manifest]
                or verified["packet_count"] != len(expected) or verified["packets_sha256"] != pins["packets_sha256"]
                or verified["waveform_sha256"] != sha(wave) or verified["manifest_sha256"] != sha(manifest)):
            raise ValueError("cold read differs from the expected bank, fields or member bytes")
        damage = verify_damage(scratch, bank_bytes, ledger)
        bank_hash = sha(bank_bytes)
        bundle = args.output.parent / (args.output.name + ".files") / bank_hash
        write_members(bundle, [*members, bank_bytes], names=(*FILES, "archive.nor"))
    summary = dict(schema="asend.archive-check.v1", input_kind=kind, subject_id=args.subject_id,
                   session_id=expected[0]["session_id"], model_version=expected[0]["model_version"],
                   timestamp_utc=args.timestamp_utc, trials=len({p["trial_id"] for p in expected}),
                   packets=len(expected), packets_by_source=dict(Counter(p["source"] for p in expected)),
                   receipt_sha256=receipt_hash, **pins, waveform_sha256=verified["waveform_sha256"],
                   waveform_source=SOURCES[recording.source], waveform_label=recording.label,
                   manifest_sha256=verified["manifest_sha256"], bank_sha256=bank_hash,
                   archive_directory=str(bundle.relative_to(args.output.parent)), software_cold_read=True,
                   all_packet_fields_match=True, all_member_bytes_match=True, damage_check=damage)
    atomic_write(args.output, (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="blind active-send or completed paired predictions JSON")
    parser.add_argument("waveform", type=Path, help="compact EXO1 waveform for this archive")
    parser.add_argument("--subject-id", required=True)
    parser.add_argument("--timestamp-utc", required=True, help="export/manifest UTC time, include Z")
    parser.add_argument("--session-id", help="required for active-send; paired uses the blind ledger session")
    parser.add_argument("--policy", choices=MODELS, help="paired policy (default agreement; ten for legacy inputs)")
    parser.add_argument("--receipt", type=Path, help="check both SHA-256 values against a prior receipt")
    parser.add_argument("--output", type=Path, default=Path("build/active-send-archive.json"))
    args = parser.parse_args()
    try:
        archive(args)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"archive: {exc}\n")
    print(args.output)
