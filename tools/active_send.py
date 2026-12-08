"""Decode attention-coded binary answers before unblinding same-trial confirmations."""
import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import numpy as np
from scipy.io import loadmat

from engram.cartridge import atomic_write, write_sidecar
from tools.paired_memory_score import error_counts
from tools.recognition import predict
from tools.wave_archive import nor_roundtrip

LOCK = Path(__file__).with_name("active-send-sources.json")
CHANNELS = (("P7", "P8"), ("P3", "P4"), ("PO7", "PO8"), ("PO3", "PO4"))
METHODS = ("eeg", "eye", "pre")
TRAIN = np.repeat([1, 0], 24)


def packed(obj):
    return json.dumps(obj, separators=(",", ":"), allow_nan=False).encode()


def save(path, obj):
    atomic_write(path, (json.dumps(obj, indent=2, allow_nan=False) + "\n").encode())


def source(path, pin, fetch):
    data = path.read_bytes() if path.is_file() else b""

    def valid(raw):
        return len(raw) == pin["bytes"] and hashlib.sha256(raw).hexdigest() == pin["sha256"]

    if not valid(data):
        if not fetch:
            raise ValueError(f"Missing or changed input {path.name}. Use --fetch.")
        with urlopen(pin["url"], timeout=180) as stream:
            data = stream.read()
        if not valid(data):
            raise ValueError(f"Checksum differs for {path.name}")
        atomic_write(path, data)
    return loadmat(io.BytesIO(data), variable_names=["bciexp"], simplify_cells=True)["bciexp"]


def value(x):
    if isinstance(x, str) and x in ("yes", "no"):
        return int(x == "yes")
    if np.size(x):
        raise ValueError("Unexpected answer encoding")
    return None


def windows(signal, onsets, signs, bounds, baseline):
    def avg(lo, hi):
        # Each flash contributes equally; sign refers only to green's displayed side.
        indices = onsets[:, None] + np.arange(lo, hi)
        return signal[:, indices].mean(axis=2)
    base = avg(*baseline)
    return np.concatenate([((avg(lo, hi) - base) @ signs) / len(signs) for lo, hi in bounds])


def features(data, eye, stim, feedback_index):
    edges = np.diff(stim.astype(int), axis=1, prepend=0) > 0
    onsets = np.flatnonzero(edges.any(axis=0))
    if tuple(edges.sum(axis=1)) != (5, 5) or len(onsets) != 10:
        raise ValueError("Expected ten distinct flash onsets, five per side")
    if onsets[0] < 50 or onsets[-1] + 90 > min(data.shape[1], feedback_index):
        raise ValueError("Feature window exceeds the pre-feedback recording")
    signs = np.where(edges[0, onsets], 1, -1)
    post = [(30, 45), (45, 60), (60, 75), (75, 90)]
    # ceil of each boundary on the 250 Hz grid; all windows are half open.
    pre = [(-50, -37), (-37, -25), (-25, -12), (-12, 0)]
    return dict(eeg=windows(data, onsets, signs, post, (-25, 0)),
                eye=windows(eye, onsets, signs, post, (-25, 0)),
                pre=windows(data, onsets, signs, pre, (-50, 0)))


def prepare(b):
    expected = [value(x) for x in b["expected"][:48]]
    if expected != TRAIN.tolist() or np.any(b["feedbacksamp"][:48] != 0):
        return None, None, "Two prescribed no-feedback calibration blocks unavailable"
    n = len(b["intention"])
    labels = list(b["label"])
    if (b["srate"] != 250 or b["data"].shape != (len(labels), 4000, n)
            or b["stim"].shape != (2, 4000, n) or n != 168):
        raise ValueError("Unexpected clock, channels, or block count")
    trials, excluded = [], []
    vectors = {k: [] for k in METHODS}
    for i in range(n):
        feedback = int(b["feedbacksamp"][i])
        if i >= 48 and feedback == 0:
            excluded.append(i + 1)
            continue
        channels = b["data"][:, :, i]
        scalp = np.stack([channels[labels.index(left)] - channels[labels.index(right)]
                          for left, right in CHANNELS])
        eye = np.stack([b["heog"][:, i], b["veog"][:, i]])
        f = features(scalp, eye, b["stim"][:, :, i], feedback - 1 if feedback else 4000)
        for k in METHODS:
            vectors[k].append(f[k].tolist())
        if i >= 48:
            trials.append(i + 1)
    return dict(trials=trials, features=vectors), excluded, None


def receive(packet):
    if set(packet) != {"trials", "features"} or set(packet["features"]) != set(METHODS):
        raise ValueError("Unexpected fields supplied to blinded receiver")
    ids = packet["trials"]
    if len(set(ids)) != len(ids) or any(type(i) is not int or i <= len(TRAIN) for i in ids):
        raise ValueError("Invalid test trial IDs")
    result = {}
    for k in METHODS:
        x = np.asarray(packet["features"][k], dtype=float)
        if x.shape != (len(TRAIN) + len(ids), 8 if k == "eye" else 16) or not np.isfinite(x).all():
            raise ValueError("Non-finite or misaligned features")
        result[k] = predict(x[:48], TRAIN, x[48:]).tolist()
    return dict(trials=ids, predictions=result)


def export_packets(ledger, subject_id, session_id, timestamp_utc):
    """Convert a frozen receive() response without loading scoring references."""
    if not isinstance(ledger, dict) or set(ledger) != {"trials", "predictions"}:
        raise ValueError("expected a blind trials/predictions ledger")
    trials, predictions = ledger["trials"], ledger["predictions"]
    if (not isinstance(trials, list) or not trials
            or any(type(t) is not int or not 49 <= t <= 168 for t in trials)
            or len(trials) != len(set(trials))):
        raise ValueError("invalid held-out trial IDs")
    if not isinstance(predictions, dict) or set(predictions) != set(METHODS):
        raise ValueError("expected exactly the three frozen prediction streams")
    streams = (("eeg", "active_send_eeg", 120, 360), ("eye", "eog_control", 120, 360),
               ("pre", "prestim_control", -200, 0))
    for values in predictions.values():
        if (not isinstance(values, list) or len(values) != len(trials)
                or any(type(x) is not int or x not in (0, 1) for x in values)):
            raise ValueError("invalid or misaligned binary predictions")
    for i, trial in enumerate(trials):
        for method, source_name, start, end in streams:
            yield dict(schema="asend.v0", intent_label=("no", "yes")[predictions[method][i]],
                       delivery_status="delivered", confidence=None, source=source_name,
                       model_version="reichert-receiver@378c5945c86d3da4ed2a1cc145acacc98418be1f",
                       subject_id=subject_id, session_id=session_id, trial_id=str(trial),
                       timestamp_utc=timestamp_utc, sample_rate_hz=250,
                       window_ms={"start": start, "end": end})


def stats(x):
    a = np.asarray(x, dtype=float)
    if not len(a):
        return dict(people=0, mean=None, ci95=None)
    rng = np.random.default_rng(519)
    ci = np.quantile(rng.choice(a, (10000, len(a))).mean(axis=1), [.025, .975]).tolist()
    return dict(people=len(a), mean=float(a.mean()), ci95=ci)


def counts(rows, method, key):
    pairs = [(r[method], r[key]) for r in rows if r[key] is not None and r[method] is not None]
    totals = [sum(target == bit for _, target in pairs) for bit in (0, 1)]
    hits = [sum(guess == target == bit for guess, target in pairs) for bit in (0, 1)]
    balanced = sum(h / n for h, n in zip(hits, totals)) / 2 if all(totals) else None
    return dict(n=sum(totals), hits=sum(hits), balanced=balanced)


def summarize(people):
    per_person = {}
    objective_triples = []
    for person, rows in people.items():
        obj = [r for r in rows if r["objective"]]
        private = [r for r in rows if not r["objective"]]
        measures = {k: counts(rows, k, "intention") for k in (*METHODS, "online")}
        measures["objective_intent"] = counts(obj, "eeg", "intention")
        measures["personal_intent"] = counts(private, "eeg", "intention")
        measures["objective_key"] = counts(obj, "eeg", "expected")
        per_person[person] = measures
        for r in obj:
            if r["expected"] is not None and r["intention"] is not None:
                objective_triples.append((r["expected"], r["intention"], r["eeg"]))
    scores = {}
    for k in next(iter(per_person.values())):
        ms = [p[k] for p in per_person.values()]
        scores[k] = dict(**stats([m["balanced"] for m in ms if m["balanced"] is not None]),
                         hits=sum(m["hits"] for m in ms), n=sum(m["n"] for m in ms))
    deltas = {k: stats([p["eeg"]["balanced"] - p[k]["balanced"] for p in per_person.values()
                       if p["eeg"]["balanced"] is not None and p[k]["balanced"] is not None])
              for k in ("eye", "pre")}
    passed = (scores["eeg"]["mean"] >= .7 and scores["eeg"]["ci95"][0] >= .6
              and all(v["ci95"][0] > 0 for v in deltas.values()))
    return dict(scores=scores, paired_eeg_minus=deltas, objective_error_table=error_counts(objective_triples),
                gate_passed=passed, by_person=per_person)


def run(cache, fetch, audit):
    refs, exclusions = {}, {}
    for name, pin in sorted(json.loads(LOCK.read_bytes()).items()):
        person = Path(name).stem
        b = source(cache / name, pin, fetch)
        packet, missing, reason = prepare(b)
        if reason:
            exclusions[person] = dict(reason=reason, file_trials=len(b["intention"]))
            continue
        if missing:
            exclusions[person] = dict(no_feedback_time_trials=missing)
        raw = nor_roundtrip(packed(packet))
        reply = subprocess.run([sys.executable, "-m", "tools.active_send", "receive"],
                               cwd=Path(__file__).resolve().parents[1], input=raw,
                               stdout=subprocess.PIPE, check=True)
        predictions = json.loads(reply.stdout)
        if predictions["trials"] != packet["trials"]:
            raise ValueError("Mismatched trial IDs")
        save(audit / person / "predictions.json", predictions)
        keys = []
        for trial in packet["trials"]:
            i = trial - 1
            expected = value(b["expected"][i])
            objective = i < len(b["intention"]) - 24
            if objective != (expected is not None):
                raise ValueError("Question block and objective reference disagree")
            keys.append(dict(trial=trial, objective=objective, expected=expected,
                             intention=value(b["intention"][i]), online=value(b["feedback"][i])))
        save(audit / person / "key.json", keys)
        refs[person] = len(keys)
    people = {}
    for person, n in refs.items():
        directory = audit / person
        pred = json.loads((directory / "predictions.json").read_bytes())
        keys = json.loads((directory / "key.json").read_bytes())
        if (len(keys) != n or [r["trial"] for r in keys] != pred["trials"]
                or any(len(pred["predictions"][k]) != n for k in METHODS)):
            raise ValueError("Incomplete or misaligned trial ledger")
        people[person] = [dict(**r, **{k: pred["predictions"][k][i] for k in METHODS})
                          for i, r in enumerate(keys)]
    return dict(dataset="Reichert et al., 2020", excluded=exclusions, **summarize(people))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("receive")
    lab = modes.add_parser("run")
    lab.add_argument("cache", type=Path)
    lab.add_argument("output", type=Path)
    lab.add_argument("--fetch", action="store_true")
    lab.add_argument("--audit-dir", type=Path)
    export = modes.add_parser("export", help="convert an existing blind predictions.json to ASEND v0")
    export.add_argument("predictions", type=Path)
    export.add_argument("sidecar", type=Path)
    export.add_argument("--subject-id", required=True)
    export.add_argument("--session-id", required=True)
    export.add_argument("--timestamp-utc", help="packet export time; defaults to current UTC")
    args = parser.parse_args()
    if args.mode == "receive":
        print(json.dumps(receive(json.load(sys.stdin))))
    elif args.mode == "export":
        if args.sidecar.resolve() == args.predictions.resolve():
            parser.error("choose a separate file for the ASEND sidecar")
        stamp = args.timestamp_utc or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            ledger = json.loads(args.predictions.read_bytes())
            write_sidecar(args.sidecar, export_packets(ledger, args.subject_id, args.session_id, stamp))
        except (ValueError, OSError) as exc:
            parser.exit(2, f"export: {exc}\n")
    elif args.audit_dir:
        save(args.output, run(args.cache, args.fetch, args.audit_dir))
    else:
        with TemporaryDirectory() as tmp:
            save(args.output, run(args.cache, args.fetch, Path(tmp)))
