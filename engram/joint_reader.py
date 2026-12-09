"""Read both visit membership and recorded valence from one cold software archive."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from engram.active_packet import decode_sidecar, encode_packet
from engram.event_affect_reader import FILES, LABELS, LINE_BYTES, STAMP, headers, witness
from engram.packet_bank import read_archive

VISITS = 64
N_FIELDS = 4 * VISITS


def ledger(codes):
    if len(codes) != N_FIELDS or set(codes) - LABELS.keys():
        raise ValueError("invalid joint field roster")
    rows = []
    for i, code in enumerate(codes):
        packet = dict(headers(f"j{i:03}"), intent_label=LABELS[code],
                      delivery_status="unknown" if code == "?" else "delivered")
        raw = encode_packet(packet)
        if len(raw) >= LINE_BYTES:
            raise ValueError("joint packet exceeds fixed width")
        rows.append(raw.ljust(LINE_BYTES - 1) + b"\n")
    return b"".join(rows)


def answers(codes):
    claims, feelings = [], []
    for i in range(VISITS):
        item, visit, feedback, feeling = codes[4*i:4*i+4]
        identified = item == "LR"[(i % 4)//2] and visit == "LR"[i % 2]
        claims.extend("Y" if identified and feedback == option else "?" for option in "LR")
        feelings.append(feeling)
    return dict(claims="".join(claims), feelings="".join(feelings))


def read(directory):
    if {p.name for p in directory.iterdir()} != set(FILES):
        raise ValueError("expected exactly three archive members")
    image, sidecar, manifest = members = [(directory/n).read_bytes() for n in FILES]
    wave, embedded, meta = read_archive(image)
    if ((wave, embedded, meta) != (witness(), sidecar, manifest)
            or json.loads(meta).get("created_at") != STAMP):
        raise ValueError("joint archive members differ")
    symbols = {v: k for k, v in LABELS.items()}
    codes = "".join(symbols[p["intent_label"]] for p in decode_sidecar(sidecar))
    if ledger(codes) != sidecar:
        raise ValueError("unexpected joint packet metadata, field address or status")
    pins = {n: sha256(raw).hexdigest() for n, raw in zip(FILES, members)}
    return dict(files=pins, **answers(codes))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(read(args.archive), separators=(",", ":")))
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, f"joint cold reader: {exc}\n")
