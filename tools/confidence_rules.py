"""Frozen rules for grading first-read margins independently of the legacy receiver."""
from collections import Counter
from hashlib import sha256
import json
import re

from tools.offset_rules import ZERO, readings

FIT_SEEDS = (52001, 52002)
BATCHES = {"initial": range(52101, 52109), "replication": range(52201, 52209)}


def fit_limits(blocks):
    if [b["seed"] for b in blocks] != list(FIT_SEEDS):
        raise ValueError("unexpected calibration roster")
    strengths = {"L": [], "R": []}
    for block in blocks:
        scores, known = block["scores"], block["known"]
        if (len(scores) != len(known) or Counter(known) != {"L": 256, "R": 256}
                or len(block["wave_sha256"]) != 8
                or not all(re.fullmatch("[a-f0-9]{64}", h) for h in block["wave_sha256"])):
            raise ValueError("invalid known-direction block")
        for pair, direction in zip(scores, readings(scores, ZERO)):
            if direction in strengths:
                strengths[direction].append(min(map(abs, pair)))
    if not all(strengths.values()):
        raise ValueError("missing delivered direction in calibration")
    return {side: sorted(values)[(len(values) - 1) // 4] for side, values in strengths.items()}


def grade(scores, limits):
    if set(limits) != {"L", "R"} or any(type(n) is not int or n < 0 for n in limits.values()):
        raise ValueError("invalid direction-specific confidence limits")
    first = readings(scores, ZERO)
    flags = []
    for pair, direction in zip(scores, first):
        if direction not in limits:
            flags.append(".")
        else:
            strength = min(map(abs, pair))
            flags.append("l" if strength <= limits[direction] else "o")
    return first, "".join(flags)


def load_profile(path, receipt):
    data = path.read_bytes()
    pin = sha256(data).hexdigest()
    if json.loads(receipt.read_bytes()) != {path.name: pin}:
        raise ValueError("confidence calibration digest differs")
    profile = json.loads(data)
    if profile["limits"] != fit_limits(profile["blocks"]):
        raise ValueError("confidence limits disagree with calibration trials")
    return profile["limits"], pin
