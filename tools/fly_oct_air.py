"""Replay October fly preferences from the separately recorded baseline and next-day sessions."""
import argparse
from datetime import date, timedelta
from hashlib import sha1
from io import BytesIO
import json
import math
from pathlib import Path

from engram.cartridge import atomic_write
from tools.fly_next_day import check_values, compare, digest, encoded, predictions

BASE = "fly_behavior/PAPERFIGURE_oct_vs_air_persistence/persistence_24h"
PIN_FILE = Path(__file__).resolve().parents[1] / "docs/fly-oct-air/inputs.json"
DATES = ((date(2019, 10, 9), 3), (date(2019, 10, 10), 4))


def load_member(root, name, pins, variable):
    from scipy.io import loadmat
    data = (root / name).read_bytes()
    git_blob = sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if git_blob != pins[name]:
        raise ValueError(f"Unexpected upstream bytes for {name}")
    return loadmat(BytesIO(data), simplify_cells=True, variable_names=[variable])[variable]


def align(values, positions, first=1):
    """Each entry names the baseline fly at that follow-up tunnel position."""
    if sorted(positions) != list(range(first, first + len(values))):
        raise ValueError("Follow-up positions are not a permutation of the group")
    aligned = [None] * len(values)
    for label, value in zip(positions, values):
        aligned[int(label) - first] = value
    return aligned


def oct_occupancy(tracks, wanted_date):
    times = tracks["times"]
    dates = {date.fromordinal(int(t)) - timedelta(days=366) for t in (times[0], times[-1])}
    if dates != {wanted_date}:
        raise ValueError(f"Acquisition date differs from {wanted_date}")
    odors = {str(x).strip().lower() for x in tracks["stim"][-1]}
    reference = str(tracks["refOdor"]).strip().lower()
    if odors != {"air", "oct"} or reference not in odors:
        raise ValueError("Unknown reference or odor pair")
    active = tracks["tunnelActive"].tolist()
    occ = tracks["occupancy"].tolist()
    if len(active) != 15 or any(x not in (0, 1) for x in active) or sum(active) != len(occ):
        raise ValueError("Occupancy vector does not match active tunnels")
    values = []
    for v in occ:
        if math.isnan(v):
            values.append(None)
        elif not 0 <= v <= 1:
            raise ValueError("Invalid occupancy")
        else:
            values.append(v if reference == "oct" else 1 - v)
    it = iter(values)
    return [next(it) if flag else None for flag in active], reference


def make_session(root, day):
    pins = json.loads(PIN_FILE.read_bytes())
    ids, values, references = [], [], []
    for start, batches in DATES:
        prefix = start.strftime("%y%m%d")
        folder = f"{BASE}/{prefix}_oct_vs_air_persistence"
        if day == 2:
            positions = load_member(root, f"{folder}/oct_air_twentyfourHourPositions.mat",
                                    pins, "randomizedPositions")
            if positions.shape != (batches, 15):
                raise ValueError("Unexpected identity map dimensions")
        for group in range(batches):
            first = 1 + group * 15
            hour = "00h" if day == 1 else "24h"
            name = f"{folder}/oct_air_{hour}_flies_{first:02d}_to_{first+14:02d}-processed.mat"
            tracks = load_member(root, name, pins, "flyTracks")
            local_values, ref = oct_occupancy(tracks, start + timedelta(days=day-1))
            if day == 2:
                order = positions[group].tolist()
                local_values = align(local_values, order, 1 if min(order) == 1 else first)
            ids.extend(f"{prefix}-{slot:02d}" for slot in range(first, first+15))
            values.extend(local_values)
            references.append(ref)
    return dict(day=day, ids=ids, values=values, reference_by_group=references)


def read_session(raw, day):
    obj = json.loads(raw)
    ids = [f"{d:%y%m%d}-{i:02d}" for d, n in DATES for i in range(1, 15*n+1)]
    if obj["day"] != day or obj["ids"] != ids or len(obj["values"]) != len(ids):
        raise ValueError("Unexpected session or identities")
    check_values(obj["values"])
    return obj


def forecast(raw):
    day = read_session(raw, 1)
    return dict(day1_sha256=digest(raw), ids=day["ids"], predictions=predictions(day["values"]))


def seal(first, second, pred):
    if json.loads(pred)["day1_sha256"] != digest(first):
        raise ValueError("Predictions refer to a different baseline")
    return dict(inputs_sha256=digest(PIN_FILE.read_bytes()), day1_sha256=digest(first),
                day2_sha256=digest(second), predictions_sha256=digest(pred))


def score(second, pred, receipt, pin):
    if digest(receipt) != pin:
        raise ValueError("Unexpected receipt digest")
    rec = json.loads(receipt)
    if (rec["day2_sha256"] != digest(second) or rec["predictions_sha256"] != digest(pred)
            or rec["inputs_sha256"] != digest(PIN_FILE.read_bytes())):
        raise ValueError("Sealed input digest mismatch")
    saved = json.loads(pred)
    day = read_session(second, 2)
    if saved["day1_sha256"] != rec["day1_sha256"] or saved["ids"] != day["ids"]:
        raise ValueError("Misaligned predictions")
    rows, values = saved["predictions"], day["values"]
    total = compare(rows, values)
    for item, identity in zip(total["rows"], day["ids"]):
        item["id"] = identity
    daily = {}
    for start, _ in DATES:
        indices = [i for i, name in enumerate(day["ids"]) if name.startswith(f"{start:%y%m%d}-")]
        part = compare([rows[i] for i in indices], [values[i] for i in indices])
        daily[start.isoformat()] = {k:part[k] for k in ("scored", "mae_pp", "counts")}
    return dict(receipt_sha256=pin, primary_half_beats_group=total["mae_pp"]["half"] < total["mae_pp"]["other_mean"],
                missing_day1=[i for i,r in zip(day["ids"],rows) if r is None],
                missing_day2=[i for i,v in zip(day["ids"],values) if v is None],
                by_start_date=daily, **total)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="stage", required=True)
    for stage, fields in (("session", ("root", "out")), ("predict", ("first", "out")),
                          ("seal", ("first", "second", "pred", "out")),
                          ("score", ("second", "pred", "receipt", "out"))):
        sub = subs.add_parser(stage)
        for field in fields:
            sub.add_argument(field, type=Path)
        if stage == "session":
            sub.add_argument("--day", required=True, choices=(1, 2), type=int)
        if stage == "score":
            sub.add_argument("--receipt-sha256", required=True)
    a = parser.parse_args()
    if a.stage == "session":
        result = make_session(a.root, a.day)
    elif a.stage == "predict":
        result = forecast(a.first.read_bytes())
    elif a.stage == "seal":
        result = seal(a.first.read_bytes(), a.second.read_bytes(), a.pred.read_bytes())
    else:
        result = score(a.second.read_bytes(), a.pred.read_bytes(), a.receipt.read_bytes(), a.receipt_sha256)
    atomic_write(a.out, encoded(result))
