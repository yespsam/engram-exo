"""Read one location-memory packet from stdin and emit query IDs and side estimates."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

from tools.recognition import apply_ridge
from tools.spatial_storage import posterior
from tools.wave_archive import decode


def receive(kind, packet, model=None):
    if kind == "eeg":
        meta, samples = decode(packet)
        keys = meta["source_trial_zero_based"]
        sides = apply_ridge(model, posterior(samples)).tolist()
        subject = meta["subject"]
    elif kind == "report":
        row = json.loads(packet)
        if row["schema"] != "reported-location/1":
            raise ValueError("Unknown report schema")
        keys, sides, subject = row["source_trial_zero_based"], row["sides"], row["subject"]
    else:
        raise ValueError("Unknown packet kind")
    if (len(keys) != len(sides) or not keys or len(set(keys)) != len(keys)
            or any(type(key) is not int or key < 0 for key in keys)
            or any(type(side) is not int or side not in (-1, 0, 1) for side in sides)):
        raise ValueError("Invalid query IDs or side responses")
    return dict(source=kind, subject=subject, source_trial_zero_based=keys, sides=sides)


def lookup(reply, cues, name):
    keys = reply["source_trial_zero_based"]
    if cues["subject"] != reply["subject"] or cues["source_trial_zero_based"] != keys:
        raise ValueError("Cue list belongs to a different packet")
    names = cues["objects"]
    if len(names) != len(keys) or len(set(names)) != len(names):
        raise ValueError("Expected one distinct object name per query")
    i = names.index(name.strip().casefold())
    return dict(source=reply["source"], subject=reply["subject"], object=names[i],
                side={-1: "unknown", 0: "left", 1: "right"}[reply["sides"][i]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["eeg", "report"])
    parser.add_argument("--model", type=Path)
    parser.add_argument("--cues", type=Path, help="optional cue list for display after decoding")
    parser.add_argument("--object", help="look up one previously presented object by name")
    args = parser.parse_args()
    if bool(args.cues) != (args.object is not None):
        parser.error("To look up an object, supply both --cues and --object.")
    if bool(args.model) != (args.kind == "eeg"):
        parser.error("Only EEG packets require a trained --model.")
    model = None
    if args.model:
        model = {k: np.asarray(v) for k, v in json.loads(args.model.read_bytes()).items()}
    reply = receive(args.kind, sys.stdin.buffer.read(), model)
    if args.cues:
        reply = lookup(reply, json.loads(args.cues.read_bytes()), args.object)
    print(json.dumps(reply))
