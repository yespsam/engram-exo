"""Audit only the initial measurements for possible reuse of an older fly cohort."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path

from tools.fly_next_day import SOURCE_SHA

ROOT = Path("fly_behavior/PAPERFIGURE_oct_vs_mch_persistence")
INPUTS = (
    ("190123", "01_to_10", "8da28f24374820a8f9726a57f19ecf7c79d7c0f91d79462ca17e487d65991c36"),
    ("190124", "01_to_15", "00d9ccc2593520ca381496d67d48502bc933cccf9548988d944b4a4d9a908894"),
    ("190125", "01_to_15", "7998f208a7388d74c70b5fda2062d29cc61883e7207050739c55be5ab358fe0b"),
    ("190125", "16_to_27", "b024fbd4133bde6b4f692351583c8d5be82af1b8aa52e0c106f3a718d55e15f1"),
)


def verified_mat(path, pin, name):
    from scipy.io import loadmat

    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f"Input digest mismatch: {path.name}")
    return loadmat(BytesIO(raw), variable_names=[name], simplify_cells=True)[name]


def audit(original, files):
    old = verified_mat(original, SOURCE_SHA, "daypersist")
    if old.shape != (141, 2):
        raise ValueError("Unexpected original cohort shape")
    first = old[:, 0]
    groups = []
    for date, slots, pin in INPUTS:
        path = ROOT / f"{date}_isokh11_f_0_3_24_hour_pref" / f"flies_{slots}_00_hour-processed.mat"
        tracks = verified_mat(files / path, pin, "flyTracks")
        matches = []
        for index, value in enumerate(tracks["occupancy"], start=1):
            if math.isnan(value):
                matches.append(dict(slot=index, missing=True))
                continue
            if not 0 <= value <= 1:
                raise ValueError("Invalid candidate occupancy")
            def matching_rows(p):
                return [n for n, x in enumerate(first, start=1) if abs(x - p) <= 1e-12]
            matches.append(dict(slot=index, same=matching_rows(value), flipped=matching_rows(1-value)))
        groups.append(dict(path=str(path), sha256=pin, slots=matches))
    slots = [s for group in groups for s in group["slots"]]
    valid = [s for s in slots if not s.get("missing")]
    return dict(original_sha256=SOURCE_SHA, groups=groups, candidate_slots=len(slots),
                valid=len(valid), missing=len(slots)-len(valid),
                same_hits=sum(bool(x["same"]) for x in valid),
                flipped_hits=sum(bool(x["flipped"]) for x in valid),
                either_hits=sum(bool(x["same"] or x["flipped"]) for x in valid))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("files", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(args.original, args.files), allow_nan=False, indent=2))
