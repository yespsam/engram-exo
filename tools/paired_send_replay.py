"""Regression replay with recorded EEG and reconstructed optical event lines."""
import argparse
import json
from pathlib import Path

import numpy as np

from source_memory.paired_send import CAL, LEADS, SCHEMA, TEST, blind_predict
from tools.active_send import LOCK, METHODS, save, source


def replay(data, person, expected):
    n = CAL + TEST
    labels = list(data["label"])
    lead = [labels.index(c) for c in LEADS[:-2]]
    samples = []
    left, right, trials = [], [], []
    for i in range(n):
        eeg = np.vstack((data["data"][lead, :, i], data["heog"][:, i], data["veog"][:, i]))
        ttl = data["stim"][:, :, i].copy()
        edges = np.diff(ttl.astype(int), axis=1, prepend=0) > 0
        at = np.flatnonzero(edges.any(axis=0))
        sides = edges[0, at].astype(int).tolist()
        boundary = int(data["feedbacksamp"][i])-1 if i >= CAL else int(at[-1])+200
        ttl[:, boundary:boundary+63] = 1
        trials.append(dict(trial=f"{person}/{i+1}", green_left=sides))
        samples.append(eeg.T)
        left.append(ttl[0])
        right.append(ttl[1])
    session = "recording-regression-" + person
    signal = np.concatenate(samples)
    capture = dict(session=np.array(session), origin=np.array("synthetic"), rate_hz=np.array(250),
                   unit=np.array("uV"), channels=np.array(LEADS), sample=np.arange(len(signal)),
                   uv=signal, green_left=np.concatenate(left), green_right=np.concatenate(right))
    log = dict(protocol=SCHEMA, session=session, origin="synthetic", status="complete", trials=trials)
    result = blind_predict(log, capture)["trials"]
    by_id = {name: dict(zip(expected["trials"], expected["predictions"][name])) for name in METHODS}
    for i, row in enumerate(result, CAL+1):
        if row["trial"] != f"{person}/{i}":
            raise ValueError(f"Unexpected trial at {person}/{i}")
        outputs = dict(eeg=row["decoded"], **row["controls"])
        for name in METHODS:
            if outputs[name] != ("right" if by_id[name][i] else "left"):
                raise ValueError(f"Published {name} prediction differs at {person}/{i}")
    return len(result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cache", type=Path)
    cli.add_argument("active_send_audit", type=Path)
    cli.add_argument("output", type=Path)
    a = cli.parse_args()
    pins = json.loads(LOCK.read_bytes())
    # P01 lacks the second prescribed calibration block in the source experiment.
    counts = {}
    for name in [f"P{i:02}" for i in range(2,19)]:
        filename = name + ".mat"
        b = source(a.cache / filename, pins[filename], False)
        expected = json.loads((a.active_send_audit / name / "predictions.json").read_bytes())
        counts[name] = replay(b, name, expected)
    save(a.output, dict(check="receiver_agreement_with_prior_blind_predictions", source="Reichert 2020",
                        optical_lines="reconstructed", people=len(counts), matched=sum(counts.values()),
                        tested=TEST*len(counts), matched_by_method={k: sum(counts.values()) for k in METHODS},
                        memory_recall_trials=0))
