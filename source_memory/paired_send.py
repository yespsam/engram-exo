"""Decode a paired recall session using only its blind display log and synchronized capture."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from engram.paired_packets import MODELS, paired_sidecar
from tools.active_send import CHANNELS, TRAIN, features, packed, receive, save, windows
from tools.active_send_agreement import BOUNDS, split_flashes
from tools.recognition import predict
from tools.wave_archive import nor_roundtrip

SCHEMA = "exo-paired-send/1"
CAL = len(TRAIN)
TEST = 12
LEADS = [lead for pair in CHANNELS for lead in pair] + ["HEOG", "VEOG"]


def manifest_rows(log, *, test_count=TEST):
    if (set(log) != {"protocol", "session", "origin", "status", "trials"} or log["protocol"] != SCHEMA
            or not isinstance(log["session"], str) or not log["session"] or log["status"] != "complete"
            or log["origin"] not in ("recorded", "behavior_only", "synthetic")):
        raise ValueError("Invalid or interrupted blind display log")
    rows = log["trials"]
    if not 1 <= test_count <= TEST or len(rows) != CAL + test_count or len({r["trial"] for r in rows}) != len(rows):
        raise ValueError(f"Expected 48 calibration codes and {test_count} distinct memory trials")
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


def blind_predict(log, capture=None, *, agreement=False, test_count=TEST):
    rows = manifest_rows(log, test_count=test_count)
    tests = rows[CAL:]
    result = dict(protocol=SCHEMA, session=log["session"], origin=log["origin"], status=log["status"],
                  trials=[dict(trial=r["trial"], decoded=None, controls={"eye": None, "pre": None})
                          for r in tests])
    if agreement:
        for row in result["trials"]:
            row["readings"] = {"first": None, "last": None}
    if log["origin"] == "behavior_only":
        if capture is not None:
            raise ValueError("Behavioral rehearsal cannot import an EEG recording")
        return result
    if capture is None:
        raise ValueError("A synchronized recording is required")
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
    all_features = {k: [] for k in ("eeg", "eye", "pre")}
    halves = {name: [] for name in ("first", "last")}
    valid_tests = []
    leads = [labels.index(k) for k in LEADS]
    previous_end = -1
    for i, (row, (events, end)) in enumerate(zip(rows, batches)):
        if [side for _, side in events] != row["green_left"]:
            raise ValueError("Measured stimulus sides disagree with the blind log")
        start = events[0][0] - 50
        if start < 0 or start <= previous_end:
            raise ValueError("Insufficient or overlapping prestimulus baseline")
        previous_end = end
        # Slice before differencing to retain only the pre-confirmation recording.
        v = values[start:end, leads].T.astype(float)
        if not np.isfinite(v).all():
            if i < CAL:
                raise ValueError("Non-finite calibration trial")
            continue
        stim = np.zeros((2, end-start), dtype=np.int8)
        for at, side in events:
            stim[1-side, at-start] = 1
        scalp = v[:8:2] - v[1:8:2]
        f = features(scalp, v[8:], stim, end-start)
        if agreement:
            times, signs, (_, first, last) = split_flashes(stim, end-start)
            for name, indices in (("first", first), ("last", last)):
                halves[name].append(windows(scalp, times[indices], signs[indices], BOUNDS, (-25, 0)))
        for k in all_features:
            all_features[k].append(f[k].tolist())
        if i >= CAL:
            valid_tests.append(i+1)
    if valid_tests:
        packet = dict(trials=valid_tests, features=all_features)
        rows_out = receive(json.loads(nor_roundtrip(packed(packet))))
        for position, index in enumerate(rows_out["trials"]):
            row = result["trials"][index-1-CAL]
            directions = {k: "right" if bits[position] else "left"
                          for k, bits in rows_out["predictions"].items()}
            row["decoded"] = directions["eeg"]
            row["controls"] = {k: directions[k] for k in ("eye", "pre")}
        if agreement:
            for name, vectors in halves.items():
                x = np.asarray(vectors)
                bits = predict(x[:CAL], TRAIN, x[CAL:])
                for index, bit in zip(valid_tests, bits):
                    result["trials"][index-1-CAL]["readings"][name] = "right" if bit else "left"
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest", type=Path)
    cli.add_argument("predictions", type=Path)
    cli.add_argument("--capture", type=Path, help="250 Hz NPZ file with EEG and physical optical markers")
    cli.add_argument("--packets", type=Path, help="optional blind ASEND JSON Lines output")
    cli.add_argument("--policy", choices=MODELS, default="agreement")
    cli.add_argument("--subject-id", help="anonymous subject identifier for the packet ledger")
    cli.add_argument("--timestamp-utc", help="packet export time, ending in Z")
    args = cli.parse_args()
    if args.packets and (not args.subject_id or not args.timestamp_utc):
        cli.error("--packets requires --subject-id and --timestamp-utc")
    if args.packets and args.packets.resolve() in {p.resolve() for p in
                                                   (args.manifest, args.capture, args.predictions) if p}:
        cli.error("choose a distinct packet output")
    agreement = bool(args.packets and args.policy == "agreement")
    if args.predictions.resolve() in (args.manifest.resolve(), args.capture and args.capture.resolve()):
        cli.error("Use a distinct predictions file")
    log = json.loads(args.manifest.read_bytes())
    if args.capture:
        with np.load(args.capture, allow_pickle=False) as acquisition:
            predictions = blind_predict(log, acquisition, agreement=agreement)
    else:
        predictions = blind_predict(log, agreement=agreement)
    if args.packets:
        atomic_write(args.packets, paired_sidecar(predictions, args.subject_id, args.timestamp_utc, args.policy))
    save(args.predictions, predictions)
    print(hashlib.sha256(args.predictions.read_bytes()).hexdigest())
