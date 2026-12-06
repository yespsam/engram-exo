"""Extract an independent gaze-only control from the authors' EyeLink recordings."""
import argparse
import csv
from collections import Counter
import json
import math
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from tools.recognition import WINDOWS
from tools.recognition_data import BASE, annex, check_snapshot, digest, download, inputs


def summarize(samples):
    values = np.array(samples, dtype=float).reshape(-1, 4)
    features = []
    for start, stop in WINDOWS:
        block = values[(values[:, 0] >= start) & (values[:, 0] < stop), 1:]
        good = block[np.isfinite(block).all(axis=1) & (block[:, 2] > 0)]
        means = good.mean(axis=0).tolist() if len(good) else [None] * 3
        features.extend(means + [1 - len(good) / len(block) if len(block) else 1.0])
    return features


def parse(lines):
    trial = None
    trials = []
    for line in lines:
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "END":
            trial = None  # Incomplete final messages cannot identify a trial.
        if fields[0] == "SAMPLES":
            if ("LEFT" in fields) == ("RIGHT" in fields) or "GAZE" not in fields:
                raise ValueError("Expected monocular gaze samples in screen coordinates")
        if fields[0] == "MSG" and len(fields) >= 3:
            time = int(fields[1])
            msg = " ".join(fields[2:])
            if msg == "obj_img":
                if trial is not None:
                    raise ValueError("Overlapping object presentations")
                trial = dict(onset=time, samples=[])
            elif trial is not None:
                if msg == "rate_conf":
                    trial["prompt_ms"] = time - trial["onset"]
                elif msg.startswith("!V TRIAL_VAR "):
                    name, value = msg[len("!V TRIAL_VAR "):].split(" ", 1)
                    trial[name] = value
                elif msg == "TRIAL_RESULT 0":
                    trial["features"] = summarize(trial.pop("samples"))
                    trials.append(trial)
                    trial = None
        elif trial is not None and fields[0].isdigit() and len(fields) >= 4:
            offset = int(fields[0]) - trial["onset"]
            if WINDOWS[0][0] <= offset < WINDOWS[-1][1]:
                trial["samples"].append([offset] + [float(v) if v != "." else math.nan
                                                   for v in fields[1:4]])
    return trials


def extract(snapshot, cache, sub, asc):
    _, targets, _ = inputs(snapshot, cache, sub)
    table = snapshot / sub / "beh" / f"{sub}_task-SearchSupRecFamTest_beh.tsv"
    with table.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    with asc.open(encoding="latin-1") as f:
        eye = parse(f)
    # Ignore whitespace in names ("Readinglights" / "Reading lights"). Require a
    # unique object, task and scene, and preserve the order of every retained match.
    def key(obj, task, scene):
        return ("".join(obj.split()), task, scene)
    expected = [key(r["obj"], "Recognition " + r["task"], r["scene"]) for r in rows]
    if len(set(expected)) != len(expected):
        raise ValueError("Ambiguous behavioral identity")
    indices = {k: i for i, k in enumerate(expected)}
    keys = [key(e.get("obj", ""), e.get("task", ""), e.get("scene", "")) for e in eye]
    counts = Counter(keys)
    matched = {}
    for k, e in zip(keys, eye):
        if k in indices and counts[k] == 1 and e.get("prompt_ms", 0) > WINDOWS[-1][1]:
            matched[indices[k]] = e
    if list(matched) != sorted(matched):
        raise ValueError(f"EyeLink sequence out of order for {sub}")
    selected = [matched.get(i) for i, r in enumerate(rows) if r["obj_type"] == "Target"]
    features = [e["features"] if e is not None else [None] * (4 * len(WINDOWS)) for e in selected]
    delays = [e["prompt_ms"] for e in matched.values()]
    if not delays:
        raise ValueError(f"No valid gaze trials for {sub}")
    return dict(samples=[s for s, _ in targets], features=features,
                matched=[e is not None for e in selected], all_rows_matched=len(delays),
                prompt_ms=[min(delays), max(delays)])



def convert(snapshot, cache, sub, executable, eye_dir):
    rel = Path(sub, "eyetrack", f"{sub}_task-SearchSupRecFam_eyetrack.EDF")
    path = eye_dir / rel.name
    sha = annex(snapshot / rel)[1]
    raw = path.read_bytes() if path.exists() else download(BASE + rel.as_posix())
    if digest(raw) != sha:
        raise ValueError(f"EyeLink checksum mismatch for {sub}")
    if not path.exists():
        path.write_bytes(raw)
    with tempfile.TemporaryDirectory(dir=cache) as directory:
        # Short relative names also work with older EDF2ASC versions.
        temp = Path(directory).resolve()
        os.symlink(path.resolve(), temp / "input.edf")
        subprocess.run([executable, "-y", "input.edf"], cwd=temp, check=True,
                       stdout=subprocess.DEVNULL)
        return extract(snapshot, cache, sub, temp / "input.asc")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("gaze_dir", type=Path)
    parser.add_argument("--edf2asc", default="edf2asc")
    parser.add_argument("--eye-dir", type=Path)
    args = parser.parse_args()
    check_snapshot(args.snapshot)
    args.cache.mkdir(parents=True, exist_ok=True)
    eye_dir = args.eye_dir or args.cache / "eye"
    eye_dir.mkdir(parents=True, exist_ok=True)
    args.gaze_dir.mkdir(parents=True, exist_ok=True)
    for folder in sorted(args.snapshot.glob("sub-*")):
        sub = folder.name
        result = convert(args.snapshot, args.cache, sub, args.edf2asc, eye_dir)
        (args.gaze_dir / f"{sub}.json").write_text(json.dumps(result, allow_nan=False))
        print(f"{sub} gaze verified", flush=True)
