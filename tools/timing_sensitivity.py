"""Shift held-out auditory stimulus markers while keeping the EEG and model fixed."""
import argparse
import hashlib
import json
from pathlib import Path

from engram.cartridge import atomic_write, decode
from engram.experiment import trial_features
from .oddball import DATASET, fixed_threshold


def evaluate(train, test):
    threshold, direction = fixed_threshold(train)
    offsets = (-4, -1, 0, 1, 4)
    values = {shift: list(trial_features(test, shift)) for shift in offsets}
    include = [i for i in range(len(test.events)) if all(values[d][i][2] is None for d in offsets)]
    classes = [test.events[i][1] for i in include]
    targets, ordinary = classes.count(1), classes.count(2)
    if not targets or not ordinary:
        raise ValueError("common accepted trial set lacks one class")
    predicted = {}
    for d in offsets:
        predicted[d] = [direction * (values[d][i][1] - threshold) >= 0 for i in include]
    rows = []
    for d in offsets:
        guesses = predicted[d]
        tp = sum(guess and cue == 1 for cue, guess in zip(classes, guesses))
        tn = sum(not guess and cue == 2 for cue, guess in zip(classes, guesses))
        rows.append({"shift_samples":d, "shift_ms":1000*d/test.rate,
                     "changed_vs_zero":sum(a != b for a,b in zip(guesses, predicted[0])),
                     "tp":tp, "tn":tn, "balanced_accuracy":round((tp/targets+tn/ordinary)/2, 6)})
    return {"rate_hz":test.rate, "threshold_uv":round(threshold, 6), "targets":targets,
            "ordinary":ordinary, "excluded_from_common_set":len(test.events)-len(include),
            "scenarios":rows}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--directory", type=Path, default=Path("build/oddball"))
    cli.add_argument("--out", type=Path, default=Path("build/timing-sensitivity.json"))
    args = cli.parse_args()
    spec = Path(__file__).resolve().parents[1]/"docs"/"oddball-result.json"
    expected = json.loads(spec.read_text())["runs"]
    paths = [args.directory/f"run-{item['run']}.exo" for item in expected]
    if args.out.resolve() in {p.resolve() for p in [spec, *paths]}:
        cli.exit(2, "output must differ from inputs\n")
    records = []
    for path, item in zip(paths, expected):
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != item["exo_sha256"]:
            cli.exit(2, f"input differs from published benchmark: {path}\n")
        records.append(decode(data))
    report = {"dataset": DATASET, "participant": "sub-001", "calibration_run": 1, "test_run": 2,
              "perturbation": "artificial event-index shift on recorded auditory EEG",
              **evaluate(*records)}
    report["input_sha256"] = [item["exo_sha256"] for item in expected]
    text = json.dumps(report, indent=2)+"\n"
    atomic_write(args.out, text.encode())
    print(text, end="")


if __name__ == "__main__":
    main()
