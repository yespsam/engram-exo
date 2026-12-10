"""Validate a four-cue instrument recording; this entry point does not fit or run a decoder."""
import argparse
import hashlib
import io
import json
from pathlib import Path
from zipfile import BadZipFile

import numpy as np

from source_memory.paired_format import LEADS, capture_blocks, display_rows, pulse_edges


DIRECTIONS = ("left", "right", "right", "left")


def inspect(log, instructions, capture):
    rows = display_rows(log, len(DIRECTIONS))
    if log["origin"] != "recorded":
        raise ValueError("This intake requires a recorded session")
    expected = [dict(trial=row["trial"], physical=side) for row, side in zip(rows, DIRECTIONS)]
    if instructions != dict(session=log["session"], trials=expected):
        raise ValueError("Known instructions, trial IDs, order or session differ")
    values, labels, left, right, batches = capture_blocks(log, capture, rows)
    if values.dtype.kind not in "fiu":
        raise ValueError("Expected real numeric voltages")
    leads = values[:, [labels.index(name) for name in LEADS]]
    if not np.isfinite(leads).all():
        raise ValueError("Missing or non-finite EEG/EOG samples in the short capture")
    flat = [name for i,name in enumerate(LEADS) if np.all(leads[:, i] == leads[0, i])]
    if all(name in flat for name in LEADS[:-2]):
        raise ValueError("All required scalp channels are flat")
    edges = [pulse_edges(left), pulse_edges(right)]
    trials = []
    previous_end = -1
    for row, cue, (flashes, end) in zip(rows, expected, batches):
        if row["green_left"] != [s for _,s in flashes]:
            raise ValueError("Measured flash positions differ from blind display")
        if flashes[0][0]-50 <= previous_end:
            raise ValueError("Missing or overlapping baseline before trial")
        previous_end = end
        # groups() pairs two independently measured rising edges within three samples.
        measured = [int(e[np.searchsorted(e, end)]) for e in edges]
        trials.append(dict(trial=row["trial"], instructed=cue["physical"], flash_count=len(flashes),
                           first_flash_sample=flashes[0][0], dual_end_samples=measured,
                           end_skew_samples=measured[1]-measured[0]))
    return dict(check="device_file_interface", session=log["session"], declared_origin=log["origin"],
                hardware_provenance="requires_acquisition_record", rate_hz=250, samples=len(leads),
                duration_seconds=len(leads)/250, flat_channels=flat, trials=trials,
                max_abs_end_skew_samples=max(abs(r["end_skew_samples"]) for r in trials))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "instructions", "capture"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    try:
        files = {k: p.read_bytes() for k,p in vars(args).items()}
        with np.load(io.BytesIO(files["capture"]), allow_pickle=False) as capture:
            result = inspect(json.loads(files["manifest"]), json.loads(files["instructions"]), capture)
        result["sha256"] = {k: hashlib.sha256(raw).hexdigest() for k,raw in files.items()}
    except (ValueError, OSError, BadZipFile, KeyError, IndexError, TypeError, EOFError) as exc:
        parser.exit(2, f"Device file refused: {exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
