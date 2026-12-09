"""Public roster and episode representation for the paid-probe experiment."""
from hashlib import sha256

BATCHES = {"initial": range(47101, 47109), "replication": range(47201, 47209)}
CONDITIONS = ("baseline", "bias")


def session_id(seed, condition):
    suffix = sha256(f"probe-run/{seed}/{condition}".encode()).hexdigest()[:12]
    return f"u{seed}-{suffix}"


def pack(row):
    return ({"cup": "C", "ball": "B"}[row["object"]]
            + {"left": "L", "right": "R"}[row["first"]] + {"left": "L", "right": "R"}[row["last"]])


def unpack(code):
    return dict(object={"C": "cup", "B": "ball", "?": None}[code[0]],
                first={"L": "left", "R": "right", "?": None}[code[1]],
                last={"L": "left", "R": "right", "?": None}[code[2]])
