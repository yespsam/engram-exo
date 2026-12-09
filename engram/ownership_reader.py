"""Answer a fixed roster of visit hypotheses from exactly one verified cold archive."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from engram.active_packet import REQUIRED, decode_sidecar
from engram.packet_bank import read_archive
from engram.paired_packets import MODELS
from engram.probe_reader import IDS, LABEL, STATUS
from engram.retest_policy import final_label

FILES = ("archive.nor", "packets.asend.jsonl", "archive.manifest.json")
SESSION = "repeated-visit-v1"
STAMPS = {"f": "2000-01-01T00:00:00Z", "r": "2000-01-01T00:01:00Z"}
INDEX = {trial: i for i, trial in enumerate(IDS)}


def claims(first, retest):
    if (len(first) != len(IDS) or len(retest) != len(IDS)
            or any(c not in "LRx-." for c in first + retest)):
        raise ValueError("invalid visit field roster")
    values = []
    for a, b in zip(first, retest):
        if a == "." and b != ".":
            raise ValueError("orphan retest field")
        values.append(final_label(LABEL.get(a), LABEL.get(b)))
    answers = []
    for slot in range(64):
        cue, visit, feedback = values[3*slot:3*slot+3]
        wanted = ("left", "right")
        matches = cue == wanted[(slot % 4)//2] and visit == wanted[slot % 2]
        for value in wanted:
            answers.append("Y" if matches and feedback == value else "?")
    return "".join(answers)


def read(directory):
    image, ledger, manifest = ((directory / n).read_bytes() for n in FILES)
    _, embedded, meta = read_archive(image)
    if (embedded, meta) != (ledger, manifest):
        raise ValueError("detached archive members differ")
    rows = {side: ["."] * len(IDS) for side in STAMPS}
    for packet in decode_sidecar(embedded):
        side, _, trial = packet["trial_id"].partition("-")
        if (side not in STAMPS or trial not in INDEX or packet["subject_id"] != "synthetic"
                or packet["session_id"] != SESSION or packet["source"] != "synthetic_fixture"
                or packet["model_version"] != MODELS["agreement"] or packet["timestamp_utc"] != STAMPS[side]
                or set(packet) != REQUIRED | {"sample_rate_hz", "window_ms"} or packet["confidence"] is not None
                or packet["sample_rate_hz"] != 250 or packet["window_ms"] != {"start": 120, "end": 360}):
            raise ValueError("unexpected packet metadata or visit address")
        code = {"left": "L", "right": "R", "unknown": "-" if packet["delivery_status"] == "unknown" else "x"}.get(packet["intent_label"])
        if code not in STATUS or STATUS[code] != packet["delivery_status"]:
            raise ValueError("unexpected visit readout")
        rows[side][INDEX[trial]] = code
    first, retest = ("".join(rows[side]) for side in ("f", "r"))
    pins = {n: sha256(data).hexdigest() for n, data in zip(FILES, (image, ledger, manifest))}
    return dict(files=pins, first=first, retest=retest, claims=claims(first, retest), original_owner=None)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    args = cli.parse_args()
    try:
        result = read(args.directory)
    except (ValueError, OSError) as exc:
        cli.exit(2, f"ownership reader: {exc}\n")
    print(json.dumps(result, separators=(",", ":")))
