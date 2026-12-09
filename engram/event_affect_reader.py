"""Read event content and recorded valence independently at each public visit address."""
import argparse
from array import array
from hashlib import sha256
import json
from pathlib import Path

from engram.active_packet import decode_sidecar, encode_packet
from engram.cartridge import Recording, encode
from engram.packet_bank import read_archive
from engram.paired_packets import MODELS
from engram.probe_reader import IDS

FILES = ("archive.nor", "packets.asend.jsonl", "archive.manifest.json")
STAMP = "2000-01-01T00:00:00Z"
LINE_BYTES = 384
LABELS = {"L": "left", "R": "right", "?": "unknown"}


def witness():
    return encode(Recording(0, "sim:storage-check", 250, array("f", [0.0]*250), []))


def headers(trial):
    return dict(schema="asend.v0", source="synthetic_fixture", model_version=MODELS["agreement"],
                subject_id="synthetic", session_id="record-stream-v1", timestamp_utc=STAMP,
                confidence=None, trial_id=trial, sample_rate_hz=250, window_ms=dict(start=120, end=360))


def ledger(codes):
    if len(codes) != len(IDS) or any(c not in LABELS for c in codes):
        raise ValueError("invalid final field roster")
    rows = []
    for trial, code in zip(IDS, codes):
        packet = dict(headers(trial), intent_label=LABELS[code], delivery_status="unknown" if code == "?" else "delivered")
        raw = encode_packet(packet)
        if len(raw) >= LINE_BYTES:
            raise ValueError("packet exceeds fixed-width record")
        rows.append(raw.ljust(LINE_BYTES - 1) + b"\n")
    return b"".join(rows)


def answers(codes):
    objects = {"L":"cup", "R":"ball", "?":None}
    places = {"L":"left", "R":"right", "?":None}
    feelings = {"L":"unpleasant", "R":"pleasant", "?":None}
    return [dict(object=objects[codes[i]], position=places[codes[i+1]], feeling=feelings[codes[i+2]])
            for i in range(0, len(codes), 3)]


def read(directory):
    image, sidecar, manifest = ((directory/n).read_bytes() for n in FILES)
    wave, embedded, meta = read_archive(image)
    if (embedded, meta, wave) != (sidecar, manifest, witness()) or json.loads(meta).get("created_at") != STAMP:
        raise ValueError("archive members, timestamp or storage witness differ")
    codes = []
    reverse = {v:k for k,v in LABELS.items()}
    for packet in decode_sidecar(embedded):
        label = packet["intent_label"]
        if label not in reverse:
            raise ValueError("unexpected physical field label")
        codes.append(reverse[label])
    codes = "".join(codes)
    # Reconstruct the entire allowed representation, including status, order, padding and metadata.
    if ledger(codes) != embedded:
        raise ValueError("unexpected packet metadata, field roster or final status")
    pins = {n: sha256(raw).hexdigest() for n,raw in zip(FILES,(image,sidecar,manifest))}
    return dict(files=pins, visits=answers(codes))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    try:
        result = read(args.directory)
    except (ValueError, OSError) as exc:
        cli.exit(2, f"event-affect reader: {exc}\n")
    print(json.dumps(result, separators=(",", ":")))
