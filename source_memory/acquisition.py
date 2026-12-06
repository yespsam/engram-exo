"""Import one finite EEG + photodiode TTL stream sampled by the same device."""
from array import array
import csv
import io
import json
from pathlib import Path
import tempfile

from engram.cartridge import CAPACITY, HEADER, Recording, encode
from .pipeline import TRIALS, make_epochs, metadata


def bundle(stream, manifest, rate, destination):
    meta = metadata(manifest, {"trial_ids"})
    if type(rate) is not int or not 16 <= rate <= 4096:
        raise ValueError("invalid sample rate")
    rows = csv.DictReader(stream)
    if rows.fieldnames != ["sample", "uv", "optical"]:
        raise ValueError("expected sample,uv,optical from one acquisition clock")
    uv, pulses = array("f"), []
    rising = None
    for index, row in enumerate(rows):
        if None in row or int(row["sample"]) != index or row["optical"] not in ("0", "1"):
            raise ValueError("invalid TTL level, dropped or duplicated sample")
        if HEADER.size + 4*(index+1) > CAPACITY:
            raise ValueError("session exceeds the EXO1 bank capacity")
        uv.append(float(row["uv"]))
        if row["optical"] == "1" and rising is None:
            if index == 0:
                raise ValueError("start acquisition before the first cue")
            rising = index
        elif row["optical"] == "0" and rising is not None:
            pulses.append((rising, index))
            if len(pulses) > TRIALS:
                raise ValueError("too many optical pulses")
            rising = None
    if rising is not None:
        raise ValueError("incomplete final optical pulse")
    session = meta["session"]
    rec = Recording(int(meta["origin"] == "recorded"), "sm-"+session+":Pz", rate, uv, [])
    image = encode(rec)
    marker_text = io.StringIO()
    writer = csv.writer(marker_text)
    writer.writerow(["session", "cue_sample", "choices_sample"])
    writer.writerows((session, cue, choices) for cue, choices in pulses)
    markers = marker_text.getvalue()
    epochs = make_epochs(rec, manifest, io.StringIO(markers))
    destination = Path(destination)
    if destination.exists():
        raise ValueError("session directory already exists")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staging = Path(tmp) / "session"
        staging.mkdir()
        (staging/"record.exo").write_bytes(image)
        (staging/"edges.csv").write_bytes(markers.encode())
        (staging/"epochs.json").write_text(json.dumps(epochs, allow_nan=False), encoding="utf-8")
        staging.rename(destination)
    return {"session": session, "samples": len(uv), "pulses": len(pulses)}
