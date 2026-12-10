"""Separate the two published odor-preference sessions, predict, seal, then score."""
import argparse
from hashlib import sha256
import json
import math
from pathlib import Path
from statistics import mean

from engram.cartridge import atomic_write

SOURCE_SHA = "70d46b036ca860ebbe8d019118de03e3f20438e9ef9489a15c3a95c59be2bf37"
METHODS = ("own", "other_mean", "half")
N = 141


def digest(raw):
    return sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, allow_nan=False, separators=(",", ":")) + "\n").encode()


def check_values(values):
    if not isinstance(values, list) or any(v is not None and
            (type(v) not in (float, int) or not 0 <= v <= 1) for v in values):
        raise ValueError("Expected occupancy fractions or null")


def split(source, output):
    from io import BytesIO
    from scipy.io import loadmat

    raw = source.read_bytes()
    if digest(raw) != SOURCE_SHA:
        raise ValueError("Source MAT digest mismatch")
    a = loadmat(BytesIO(raw), variable_names=["daypersist"])["daypersist"]
    if a.shape != (N, 2):
        raise ValueError("Unexpected daypersist shape")
    days = [[None if math.isnan(v) else float(v) for v in a[:, i]] for i in (0, 1)]
    for values in days:
        check_values(values)
    for day, values in enumerate(days, start=1):
        atomic_write(output / f"day{day}.json", encoded({"day": day, "values": values}))


def session(raw, day):
    obj = json.loads(raw)
    if obj["day"] != day or len(obj["values"]) != N:
        raise ValueError("Unexpected session or row count")
    check_values(obj["values"])
    return obj["values"]


def predictions(values):
    check_values(values)
    if sum(v is not None for v in values) < 2:
        raise ValueError("At least two day-one values are required")
    rows = []
    for i, own in enumerate(values):
        if own is None:
            rows.append(None)
            continue
        other = mean(v for j, v in enumerate(values) if i != j and v is not None)
        rows.append(dict(own=own, other_mean=other, half=(own + other) / 2))
    return rows


def predict(first, output):
    raw = first.read_bytes()
    rows = predictions(session(raw, 1))
    atomic_write(output, encoded(dict(day1_sha256=digest(raw), predictions=rows)))


def seal(first, second, forecast):
    day1_hash = digest(first.read_bytes())
    pred = forecast.read_bytes()
    if json.loads(pred)["day1_sha256"] != day1_hash:
        raise ValueError("Prediction / day-one digest mismatch")
    return dict(source_sha256=SOURCE_SHA, day1_sha256=day1_hash,
                day2_sha256=digest(second.read_bytes()), predictions_sha256=digest(pred))


def compare(rows, day2):
    if len(rows) != len(day2):
        raise ValueError("Prediction / outcome row count mismatch")
    errors = {method: [] for method in METHODS}
    counts = {m: dict(win=0, tie=0, loss=0) for m in ("own", "half")}
    unscorable, audit = [], []
    for i, (row, outcome) in enumerate(zip(rows, day2), start=1):
        if row is None or outcome is None:
            unscorable.append(i)
            audit.append(dict(fly=i, day2=outcome, absolute_error_pp=None))
            continue
        pp = {m: 100 * abs(row[m] - outcome) for m in METHODS}
        for m in METHODS:
            errors[m].append(pp[m])
        for m in counts:
            gain = pp["other_mean"] - pp[m]
            counts[m]["tie" if abs(gain) <= 1e-10 else "win" if gain > 0 else "loss"] += 1
        audit.append(dict(fly=i, day2=outcome, absolute_error_pp=pp))
    if not errors["own"]:
        raise ValueError("No complete pairs")
    mae = {m: mean(values) for m, values in errors.items()}
    return dict(scored=len(errors["own"]), unscorable=unscorable, mae_pp=mae,
                gain_vs_other_mean_pp={m: mae["other_mean"] - mae[m] for m in counts},
                own_beats_other_mean=mae["own"] < mae["other_mean"], counts=counts, rows=audit)


def score(second, forecast, receipt, receipt_sha):
    ledger, pred, observed = receipt.read_bytes(), forecast.read_bytes(), second.read_bytes()
    if digest(ledger) != receipt_sha:
        raise ValueError("Receipt digest mismatch")
    rec = json.loads(ledger)
    if (rec["source_sha256"] != SOURCE_SHA or digest(pred) != rec["predictions_sha256"]
            or digest(observed) != rec["day2_sha256"]):
        raise ValueError("Predictions or source session differ from the sealed receipt")
    saved = json.loads(pred)
    if saved["day1_sha256"] != rec["day1_sha256"]:
        raise ValueError("Sealed forecast refers to a different first session")
    report = compare(saved["predictions"], session(observed, 2))
    return dict(receipt_sha256=receipt_sha, **report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="stage", required=True)
    for name, fields in (("split", ("source", "output")), ("predict", ("first", "output")),
                         ("seal", ("first", "second", "forecast", "output")),
                         ("score", ("second", "forecast", "receipt", "output"))):
        sub = subs.add_parser(name)
        for field in fields:
            sub.add_argument(field, type=Path)
        if name == "score":
            sub.add_argument("--receipt-sha256", required=True)
    args = parser.parse_args()
    if args.stage == "split":
        split(args.source, args.output)
    elif args.stage == "predict":
        predict(args.first, args.output)
    elif args.stage == "seal":
        atomic_write(args.output, encoded(seal(args.first, args.second, args.forecast)))
    else:
        atomic_write(args.output, encoded(score(args.second, args.forecast, args.receipt, args.receipt_sha256)))
