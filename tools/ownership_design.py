"""Public experiment roster and prespecified logical loss mask."""
from hashlib import sha256
import json

from engram.cartridge import atomic_write

BATCHES = {"initial": range(54101, 54109), "replication": range(54201, 54209)}
CONDITIONS = ("intact", "swap", "missing", "unlinked")
LOGS = ("decisions.jsonl", "events.jsonl", "deliveries.jsonl")


def removed_fields():
    removed = set()
    for block in range(16):
        slot = 4*block + (block//2) % 4
        for field in (range(3) if block % 2 == 0 else (2,)):
            removed.add(3*slot + field)
    return removed


def write_rows(path, rows):
    atomic_write(path, b"".join((json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n").encode() for r in rows))


def checked_logs(directory, receipt):
    pins = json.loads(receipt.read_bytes())
    data = {name: (directory/name).read_bytes() for name in LOGS}
    if pins != {name: sha256(raw).hexdigest() for name, raw in data.items()}:
        raise ValueError("sealed decision, event or dispatch log digest differs")
    return [list(map(json.loads, data[name].splitlines())) for name in LOGS]
