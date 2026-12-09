"""Regression replay with recorded EEG and reconstructed optical event lines."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

import numpy as np

from engram.active_packet import decode_sidecar
from engram.cartridge import atomic_write
from engram.packet_bank import session_manifest
from engram.paired_packets import paired_sidecar
from source_memory.paired_send import CAL, LEADS, SCHEMA, TEST, blind_predict
from tools.active_send import LOCK, METHODS, save, source
from tools.active_send_agreement import DOCS, PREDICTION


def replay(data, person, expected, *, packets_dir=None, stamp=None, frozen=None):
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
        trials.append(dict(trial=str(i+1), green_left=sides))
        samples.append(eeg.T)
        left.append(ttl[0])
        right.append(ttl[1])
    session = "recording-regression-" + person
    signal = np.concatenate(samples)
    capture = dict(session=np.array(session), origin=np.array("recorded"), rate_hz=np.array(250),
                   unit=np.array("uV"), channels=np.array(LEADS), sample=np.arange(len(signal)),
                   uv=signal, green_left=np.concatenate(left), green_right=np.concatenate(right))
    log = dict(protocol=SCHEMA, session=session, origin="recorded", status="complete", trials=trials)
    blind = blind_predict(log, capture, agreement=packets_dir is not None)
    result = blind["trials"]
    by_id = {name: dict(zip(expected["trials"], expected["predictions"][name])) for name in METHODS}
    for i, row in enumerate(result, CAL+1):
        if row["trial"] != str(i):
            raise ValueError(f"Unexpected trial at {person}/{i}")
        outputs = dict(eeg=row["decoded"], **row["controls"])
        for name in METHODS:
            if outputs[name] != ("right" if by_id[name][i] else "left"):
                raise ValueError(f"Published {name} prediction differs at {person}/{i}")
    if packets_dir is None:
        return len(result)
    ledger = paired_sidecar(blind, person, stamp, "agreement")
    packets = decode_sidecar(ledger)
    for row, packet in zip(result, packets):
        pinned = frozen[f"{person}/{row['trial']}"]
        reads = row["readings"]
        expected_reads = {k: ("right" if pinned[k] else "left") for k in ("first", "last")}
        direction = pinned["delivered"]
        expected_label = "unknown" if direction is None else ("right" if direction else "left")
        if (reads != expected_reads or row["decoded"] != ("right" if pinned["ten"] else "left")
                or packet["intent_label"] != expected_label
                or packet["delivery_status"] != ("retry" if direction is None else "delivered")):
            raise ValueError(f"Frozen agreement decision differs at {person}/{row['trial']}")
    manifest = session_manifest(ledger, stamp)
    atomic_write(packets_dir / (person + ".asend.jsonl"), ledger)
    save(packets_dir / (person + ".manifest.json"), manifest)
    return len(result), manifest["packets_sha256"], Counter(p["delivery_status"] for p in packets)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("cache", type=Path)
    cli.add_argument("active_send_audit", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--packets-dir", type=Path, help="export one verified agreement sidecar per session")
    cli.add_argument("--timestamp-utc", help="UTC timestamp for reproducible packet bytes")
    a = cli.parse_args()
    frozen = None
    baseline_hashes = {}
    digests, statuses = {}, Counter()
    if a.packets_dir:
        if not a.timestamp_utc:
            cli.error("--packets-dir requires --timestamp-utc")
        baseline_hashes = json.loads((DOCS / "active-packet-export.json").read_bytes())["files"]
        raw = (DOCS / "open-ledgers/active-send-objective/ledger.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != json.loads(PREDICTION.read_bytes())["files"]["ledger"]:
            raise ValueError("public agreement ledger differs from the prediction lock")
        frozen = {r["id"]: r for r in json.loads(raw)}
    pins = json.loads(LOCK.read_bytes())
    # P01 lacks the second prescribed calibration block in the source experiment.
    counts = {}
    for name in [f"P{i:02}" for i in range(2,19)]:
        filename = name + ".mat"
        b = source(a.cache / filename, pins[filename], False)
        prior = (a.active_send_audit / name / "predictions.json").read_bytes()
        if a.packets_dir and hashlib.sha256(prior).hexdigest() != baseline_hashes[name]["predictions_sha256"]:
            raise ValueError(f"Prior blind ledger changed for {name}")
        expected = json.loads(prior)
        result = replay(b, name, expected, packets_dir=a.packets_dir, stamp=a.timestamp_utc, frozen=frozen)
        if a.packets_dir:
            counts[name], digests[name], tally = result
            statuses.update(tally)
        else:
            counts[name] = result
    summary = dict(check="receiver_agreement_with_prior_blind_predictions", source="Reichert 2020",
                        optical_lines="reconstructed", people=len(counts), matched=sum(counts.values()),
                        tested=TEST*len(counts), matched_by_method={k: sum(counts.values()) for k in METHODS},
                        memory_recall_trials=0)
    if a.packets_dir:
        summary.update(created_at=a.timestamp_utc, packets_sha256=digests, packet_status=dict(statuses),
                       matched_agreement_decisions=sum(counts.values()))
    save(a.output, summary)
