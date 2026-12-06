"""Reproduce the fixed sub-001 two-run auditory oddball bench."""
import argparse
from array import array
import csv
import hashlib
import json
import os
from pathlib import Path
from statistics import mean
import tempfile
import urllib.request

from engram.cartridge import Recording, atomic_write, encode, decode, program_image
from engram.experiment import epoch_features, measure

DATASET = "10.18112/openneuro.ds003061.v1.1.2"
BASE = "https://s3.amazonaws.com/openneuro.org/ds003061/sub-001/eeg/sub-001_task-P300_run-"
INPUTS = {
    "1_eeg.set": "e07138cd7f7509fe40655691f61df29324f89d40141dae701407fc6cbca8646c",
    "1_events.tsv": "1851175f4a5f11c604708510ec2843ed57e9d70cdf2147fda5451878fc9b3131",
    "2_eeg.set": "4a4fd78720ebf0a00b91eba6465162da7d4cfe74c485cef0e838a7a86c963602",
    "2_events.tsv": "58afc85d5fe1e85a19ca8f0115dcc825b35a007668cc3a15518526c583b0631a",
}


def acquire(cache, name, fetch):
    path = cache / name
    expected = INPUTS[name]
    if path.exists():
        if hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            return path
        raise ValueError(f"checksum mismatch: {path}")
    if not fetch:
        raise ValueError(f"missing {path}; use --fetch to download the public recordings")
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
        scratch = Path(temp.name)
    try:
        with urllib.request.urlopen(BASE + name, timeout=60) as response, scratch.open("wb") as out:
            while chunk := response.read(1024*1024):
                out.write(chunk)
        if hashlib.sha256(scratch.read_bytes()).hexdigest() != expected:
            raise ValueError(f"download checksum mismatch: {name}")
        os.replace(scratch, path)
    finally:
        scratch.unlink(missing_ok=True)
    return path


def convert(eeg, annotations, run):
    import numpy as np
    from scipy.io import loadmat

    mat = loadmat(eeg, variable_names=["data", "srate", "chanlocs"], squeeze_me=True, struct_as_record=False)
    labels = [ch.labels for ch in mat["chanlocs"]]
    scalp = mat["data"][:64]
    pz = scalp[labels[:64].index("Pz")].astype("float64") - scalp.mean(axis=0, dtype="float64")
    samples = array("f")
    samples.frombytes(pz.astype(np.float32).tobytes())
    events = []
    rate = int(mat["srate"])
    with annotations.open(newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if row["trial_type"] != "stimulus":
                continue
            # These source event names contain the dataset's original spelling of "reponse".
            value = row["value"].split("_with_")[0]
            if value in ("oddball", "standard"):
                idx = int(row["sample"])
                if abs(idx - rate*float(row["onset"])) > 0.51:
                    raise ValueError("sample and onset disagree")
                events.append((idx, 1 if value == "oddball" else 2))
    return Recording(1, f"ds003061:s001:r{run}:Pz-CAR64", rate, samples, events)


def fixed_threshold(calibration):
    train, _ = epoch_features(calibration)
    if not all(train.values()):
        raise ValueError("both stimulus classes must have accepted calibration trials")
    center1, center2 = mean(train[1]), mean(train[2])
    threshold = (center1 + center2) / 2
    direction = 1 if center1 >= center2 else -1
    return threshold, direction


def transfer(calibration, held_out):
    threshold, direction = fixed_threshold(calibration)
    test, _ = epoch_features(held_out)
    if not all(test.values()):
        raise ValueError("both stimulus classes must have accepted test trials")
    def is_target(x):
        return direction * (x-threshold) >= 0
    tp = sum(is_target(x) for x in test[1])
    fp = sum(is_target(x) for x in test[2])
    tn = len(test[2])-fp
    return {"train_run": 1, "test_run": 2, "threshold_uv": round(threshold, 4),
            "higher_is_target": direction == 1, "tp": tp, "fn": len(test[1])-tp,
            "tn": tn, "fp": fp, "balanced_accuracy": round((tp/len(test[1]) + tn/len(test[2]))/2, 4)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("data/ds003061"))
    parser.add_argument("--out", type=Path, default=Path("build/oddball"))
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    reports, restored = [], []
    for run in (1, 2):
        eeg = acquire(args.cache, f"{run}_eeg.set", args.fetch)
        annotations = acquire(args.cache, f"{run}_events.tsv", args.fetch)
        rec = convert(eeg, annotations, run)
        image = encode(rec)
        path = args.out / f"run-{run}.exo"
        atomic_write(path, image)
        readback = decode(path.read_bytes())
        restored.append(readback)
        atomic_write(path.with_suffix(".nor"), program_image(image))
        reports.append({"run": run, "rate_hz": rec.rate, "samples": len(rec.samples),
                        "events": len(rec.events), "exo_sha256": hashlib.sha256(image).hexdigest(),
                        **measure(readback)})
    report = {"dataset": DATASET, "participant": "sub-001", "channel": "Pz-CAR64",
              "input_sha256": INPUTS, "runs": reports, "held_out": transfer(*restored)}
    text = json.dumps(report, indent=2) + "\n"
    atomic_write(args.out / "report.json", text.encode())
    print(text, end="")


if __name__ == "__main__":
    main()
