"""Decode a paired recall session using only its blind display log and synchronized capture."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from engram.cartridge import atomic_write
from engram.paired_packets import MODELS, paired_sidecar
from source_memory.paired_format import LEADS, SCHEMA, capture_blocks, display_rows, groups, pulse_edges
from tools.active_send import CHANNELS, TRAIN, features, packed, receive, save, windows
from tools.active_send_agreement import BOUNDS, split_flashes
from tools.recognition import predict
from tools.wave_archive import nor_roundtrip

CAL = len(TRAIN)
TEST = 12


def manifest_rows(log, *, test_count=TEST):
    if not 1 <= test_count <= TEST:
        raise ValueError("Invalid test count")
    return display_rows(log, CAL + test_count)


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
    values, labels, _, _, batches = capture_blocks(log, capture, rows)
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
