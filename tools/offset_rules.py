"""Public fixed-point decision and fitting rules; no waveform or episode dependencies."""
from collections import Counter
import hashlib
import json
from statistics import median

from tools.probe_design import session_id

FIT_SEED = 50001
AUDIT_SEEDS = {"initial": 50011, "replication": 50012}
BATCHES = {"initial": range(50101, 50109), "replication": range(50201, 50209)}
ARMS = ("A0", "A1", "M0", "M1")
ZERO = (0, 0)


def half_bits(pair, thresholds):
    if pair is None:
        return (None, None)
    if len(pair) != 2 or not all(type(x) is int for x in pair):
        raise ValueError("invalid integer half scores")
    return tuple(int(score >= threshold) for score, threshold in zip(pair, thresholds))


def readings(scores, thresholds):
    if len(thresholds) != 2 or not all(type(t) is int for t in thresholds):
        raise ValueError("expected two integer thresholds")
    result = []
    for pair in scores:
        a, b = half_bits(pair, thresholds)
        result.append("-" if a is None else ("x" if a != b else "LR"[a]))
    return "".join(result)


def fit_thresholds(labels, scores):
    if len(scores) != len(labels) or set(labels) != {"L", "R"}:
        raise ValueError("expected matched, labeled left/right trials")
    readings(scores, ZERO)
    fitted = []
    for half in (0, 1):
        sides = [[p[half] for label, p in zip(labels, scores) if label == side and p is not None] for side in "LR"]
        if any(not s for s in sides):
            raise ValueError("each physical class needs valid calibration trials")
        fitted.append(int((median(sides[0]) + median(sides[1])) // 2))
    return fitted


def load_profile(path, receipt):
    raw = path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    if json.loads(receipt.read_bytes()) != {path.name: sha}:
        raise ValueError("receiver profile differs from independent receipt")
    profile = json.loads(raw)
    if (profile["seed"] != FIT_SEED or Counter(profile["known"]) != {"L":256,"R":256}
            or profile["thresholds"] != fit_thresholds(profile["known"], profile["scores"])):
        raise ValueError("receiver profile disagrees with the fitting rule")
    return profile["thresholds"], sha


def arm_session(seed, condition, arm, profile_sha):
    if arm not in ARMS:
        raise ValueError("unknown receiver arm")
    version = profile_sha if arm.endswith("1") else "zero"
    sid = session_id(seed, f"offset-v1/{condition}/{version}")
    return "m"+sid[1:] if arm.startswith("M") else sid
