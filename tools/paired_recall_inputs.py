"""Build the standard synthetic NPZ and compare its optical edges to the page's marker trace."""
from hashlib import sha256
import json

import numpy as np

from source_memory.paired_fixture import synthetic_capture
from source_memory.paired_send import CAL, TEST, groups, manifest_rows
from tools.active_send import TRAIN
from tools.simulated_nor_bench import require


def load(path):
    return json.loads(path.read_bytes())


def capture_digests(path):
    names = {"session", "origin", "rate_hz", "unit", "channels", "sample", "uv", "green_left", "green_right"}
    result = {}
    with np.load(path, allow_pickle=False) as capture:
        require(set(capture.files) == names and len(capture.files) == len(names), "invalid capture array roster")
        for name in sorted(names):
            raw = capture[name]
            require(raw.dtype.kind in "iufU", "unsupported capture dtype")
            dtype = raw.dtype.newbyteorder("<")
            data = np.asarray(raw, dtype=dtype).tobytes(order="C")
            result[name] = dict(dtype=dtype.str, shape=list(raw.shape), sha256=sha256(data).hexdigest())
    return result


def pulse_intervals(level):
    changes = np.diff(level.astype(np.int8), prepend=0)
    return list(zip(np.flatnonzero(changes == 1).tolist(), np.flatnonzero(changes == -1).tolist()))


def verify_edges(log, key, trace, cap):
    rows = manifest_rows(log)
    events = groups(cap["green_left"], cap["green_right"])
    edges = trace["edges"]
    require(len(edges) == 22*len(rows) and len(events) == len(rows), "wrong number of optical boundaries")
    expected = {"green_left": [], "green_right": []}
    widths, intervals, end_gaps = [], [], []
    for i, (row, (flashes, end)) in enumerate(zip(rows, events)):
        display = edges[22*i:22*(i+1)]
        onsets = []
        for j in range(11):
            (on, state), (off, dark) = display[2*j:2*j+2]
            require(on % 4 == 0 and off % 4 == 0 and dark == "00", "display edge off the sample clock")
            start, stop = on//4, off//4
            widths.append(stop-start)
            if j < 10:
                green_left = row["green_left"][j]
                require(state == ("10" if green_left else "01") and flashes[j] == (start, green_left),
                        "stimulus position or onset differs from the displayed marker")
                expected["green_left" if green_left else "green_right"].append((start, stop))
                onsets.append(start)
            else:
                require(state == "11" and start == end, "optical end differs from the display")
                expected["green_left"].append((start, stop))
                expected["green_right"].append((start+1, stop+1))
                end_gaps.append(start-onsets[-1])
                if i >= CAL:
                    report = key["trials"][i-CAL]
                    require(report["send_end_ms"] == on and report["report_ms"] > off+4
                            and report["feedback_ms"] is None, "report does not follow the measured end")
        intervals.extend(b-a for a,b in zip(onsets, onsets[1:]))
    for channel, spans in expected.items():
        require(pulse_intervals(cap[channel]) == spans, f"{channel} does not match display rise/fall edges")
    require(set(widths) == {63} and set(intervals) == {215} and set(end_gaps) == {215},
            "optical width, spacing or end boundary differs")
    return dict(flashes=10*len(events), dual_ends=len(events), pulse_width_samples=63,
                interflash_samples=215, last_flash_to_end_samples=215, end_rise_skew_samples=1,
                samples=len(cap["sample"]), rate_hz=250)


def build_capture(base, *, seed=519):
    log = load(base/"receiver/manifest.json")
    key = load(base/"private/key.json")
    trace = load(base/"private/page-trace.json")
    require(log["origin"] == key["origin"] == "synthetic", "bench requires synthetic origin")
    encoded = TRAIN.tolist()
    for i, r in enumerate(key["trials"]):
        intended = (r["studied"] == "right") ^ (i % 4 >= 2)
        expected_report = None if i == 10 else ("left", "right")[int(intended)]
        require(r["report"] == expected_report, "planted button response differs")
        encoded.append(int(intended ^ (i % 4 in (1, 3))))
    cap = synthetic_capture(log, encoded, missing=[CAL+TEST-1], seed=seed)
    # The capture starts at recall start. Align the existing 60-trial fixture to
    # the first observed flash, then check every other edge independently.
    first = int(np.flatnonzero(cap["green_left"] | cap["green_right"])[0])
    pad = trace["edges"][0][0]//4 - first
    require(pad >= 0, "capture begins after the first flash")
    for name in ("green_left", "green_right"):
        cap[name] = np.pad(cap[name], (pad, 0))
    cap["uv"] = np.pad(cap["uv"], ((pad, 0), (0, 0)))
    cap["sample"] = np.arange(len(cap["uv"]))
    path = base/"receiver/capture.npz"
    np.savez_compressed(path, **cap)
    with np.load(path, allow_pickle=False) as saved:
        return verify_edges(log, key, trace, saved)
