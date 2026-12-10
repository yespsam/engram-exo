"""Common blind-display, optical and sampling rules for the paired-send receiver and device intake."""
import numpy as np


SCHEMA = "exo-paired-send/1"
CHANNELS = (("P7", "P8"), ("P3", "P4"), ("PO7", "PO8"), ("PO3", "PO4"))
LEADS = [lead for pair in CHANNELS for lead in pair] + ["HEOG", "VEOG"]


def display_rows(log, expected_count):
    if (set(log) != {"protocol", "session", "origin", "status", "trials"} or log["protocol"] != SCHEMA
            or not isinstance(log["session"], str) or not log["session"] or log["status"] != "complete"
            or log["origin"] not in ("recorded", "behavior_only", "synthetic")):
        raise ValueError("Invalid or interrupted blind display log")
    rows = log["trials"]
    if len(rows) != expected_count or len({r["trial"] for r in rows}) != len(rows):
        raise ValueError(f"Expected {expected_count} distinct display trials")
    for row in rows:
        if set(row) != {"trial", "green_left"} or not isinstance(row["trial"], str) or not row["trial"]:
            raise ValueError("Unexpected trial fields or ID in blind display log")
        bits = row["green_left"]
        if (len(bits) != 10 or any(type(b) is not int or b not in (0, 1) for b in bits)
                or sum(bits) != 5):
            raise ValueError("Expected ten balanced stimulus positions")
    return rows


def pulse_edges(ttl):
    if ttl.ndim != 1 or not np.isin(ttl, [0, 1]).all() or not len(ttl) or ttl[0] or ttl[-1]:
        raise ValueError("TTL must start and end low on the EEG sample clock")
    changes = np.diff(ttl.astype(np.int8), prepend=0)
    starts, stops = np.flatnonzero(changes == 1), np.flatnonzero(changes == -1)
    widths = stops - starts
    if np.any((widths < 30) | (widths > 110)):
        raise ValueError("Unexpected optical pulse duration")
    return starts


def groups(left, right):
    events = sorted([(int(i), 1) for i in pulse_edges(left)] + [(int(i), 0) for i in pulse_edges(right)])
    batches, current = [], []
    i = 0
    while i < len(events):
        at, side = events[i]
        if i+1 < len(events) and events[i+1][0] - at <= 3 and events[i+1][1] != side:
            if len(current) != 10 or at - current[-1][0] < 90:
                raise ValueError("Unmatched or early dual confirmation marker")
            batches.append((current, at))
            current = []
            i += 2
        else:
            if current and not 150 <= at - current[-1][0] <= 330:
                raise ValueError("Unexpected interval between flashes")
            current.append((at, side))
            i += 1
    if current:
        raise ValueError("Missing final confirmation marker")
    return batches


def capture_blocks(log, capture, rows):
    allowed = {"session", "origin", "rate_hz", "unit", "channels", "sample", "uv", "green_left", "green_right"}
    if (set(capture) != allowed or capture["session"].item() != log["session"]
            or capture["origin"].item() != log["origin"] or capture["rate_hz"].item() != 250
            or capture["unit"].item() != "uV"):
        raise ValueError("Recording identity, origin, clock or units disagree")
    values, clock = capture["uv"], capture["sample"]
    labels = capture["channels"].tolist()
    left, right = capture["green_left"], capture["green_right"]
    if (values.shape != (len(clock), len(labels)) or len(set(labels)) != len(labels)
            or not set(LEADS) <= set(labels) or not np.issubdtype(clock.dtype, np.integer)
            or not np.array_equal(clock, np.arange(len(clock))) or left.shape != clock.shape
            or right.shape != clock.shape):
        raise ValueError("Missing EEG channel or dropped or misaligned sample")
    batches = groups(left, right)
    if len(rows) != len(batches):
        raise ValueError("Display log and recorded optical trial count disagree")
    return values, labels, left, right, batches
