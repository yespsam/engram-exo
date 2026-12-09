"""Create fresh synthetic transmissions and seal blind receiver decisions for one allowed resend."""
import argparse
from array import array
from contextlib import closing
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import numpy as np

from engram.active_packet import encode_sidecar
from engram.cartridge import Recording, atomic_write, encode
from engram.downstream import consume
from engram.packet_bank import FILES, program_archive, read_archive, write_members
from engram.paired_packets import MODELS, readout
from engram.retry import open_log, record
from source_memory.paired_fixture import fixture, synthetic_capture
from source_memory.paired_send import CAL, LEADS, groups
from tools.active_send import save
from tools.active_send_agreement import receiver
from tools.active_send_archive import child
from tools.paired_packet_demo import STAMP, digest

SEED = 20261210
N = 200
PILOT = str(UUID(int=941))
TRIAL = str(UUID(int=58))
BATCH = "synthetic-resend-200"
LABEL = ("left", "right")


def waveform(capture, start, end):
    scalp = capture["uv"][start:end, :8].T.copy()
    stim = np.stack([capture[name][start:end] for name in ("green_left", "green_right")])
    return scalp, stim


def signal_digest(wave):
    scalp, stim = wave
    return hashlib.sha256(scalp.astype("<f4", copy=False).tobytes() + stim.tobytes()).hexdigest()


def transmit(bit, seed, mode):
    # The receiver below never receives bit, mode, or the random generator.
    schedule_seed, noise_seed = np.random.SeedSequence(seed).spawn(2)
    rng = np.random.default_rng(schedule_seed)
    sides = rng.permutation([0, 1] * 5).tolist()
    missing = mode == "missing" or (mode == "batch" and rng.random() < .05)
    log = dict(origin="synthetic", session="transmitter", trials=[dict(green_left=sides)])
    capture = synthetic_capture(log, [bit],
                                conflict_trial=0 if mode == "conflict" else None,
                                seed=noise_seed, strength=.035 if mode == "batch" else 3)
    events, end = groups(capture["green_left"], capture["green_right"])[0]
    if missing:
        capture["uv"][events[0][0] + 50, 0] = np.nan
    return waveform(capture, 0, end)


def decode(calibration, waves):
    valid = [i for i, (scalp, _) in enumerate(waves) if np.isfinite(scalp).all()]
    rows = [dict(decoded=None, readings=dict(first=None, last=None)) for _ in waves]
    if valid:
        signals = calibration + [waves[i] for i in valid]
        data = np.stack([s[0] for s in signals], axis=2)
        stim = np.stack([s[1] for s in signals], axis=2)
        stop = np.full(len(signals), data.shape[1] + 1)
        bits = receiver(data, LEADS[:8], stim, stop, list(range(CAL, len(signals))))
        for j, index in enumerate(valid):
            rows[index] = dict(decoded=LABEL[bits["ten"][j]],
                               readings={k: LABEL[bits[k][j]] for k in ("first", "last")})
    return rows


def cold_events(directory, session, ids, waves, rows, attempt, *, model_version=MODELS["agreement"]):
    timestamp = STAMP if attempt == 1 else "2000-01-01T00:01:00Z"
    packets = []
    for trial, row in zip(ids, rows):
        label, status = readout(row, "agreement")
        packets.append(dict(schema="asend.v0", source="synthetic_fixture", model_version=model_version,
                            subject_id="synthetic", session_id=session, trial_id=trial, timestamp_utc=timestamp,
                            confidence=None, delivery_status=status, intent_label=label,
                            sample_rate_hz=250, window_ms=dict(start=120, end=360)))
    # Store P8 of the first transmission as a finite EXO1 storage witness, even in the P7 dropout case.
    wave = encode(Recording(0, "retry-simulation:P8", 250, array("f", waves[0][0][1]), []))
    ledger = encode_sidecar(packets)
    with TemporaryDirectory() as tmp:
        temp = Path(tmp)
        target, chip, cold = (temp / n for n in ("target.nor", "spi.bin", "cold.nor"))
        atomic_write(target, program_archive(wave, ledger, created_at=timestamp))
        child("chip.spi", "write", target, "--file-bank", chip)
        child("chip.spi", "read", cold, "--file-bank", chip)
        image = cold.read_bytes()
        if image != target.read_bytes():
            raise ValueError("cold image differs from programmed bank")
        write_members(directory, [*read_archive(image), image], names=(*FILES, "archive.nor"))
    return consume(directory)["events"]


def decisions(directory, session, ids, waves, calibration, attempt):
    rows = decode(calibration, waves)
    events = cold_events(directory, session, ids, waves, rows, attempt)
    if [e["trial_id"] for e in events] != ids:
        raise ValueError("recovered trial order or count differs")
    return [(e, dict(readings=row["readings"], signal_sha256=signal_digest(wave),
                     status=e["delivery_status"], action=e.get("action")))
            for e, row, wave in zip(events, rows, waves)]


def apply_resends(path, directory, second, rows):
    with closing(open_log(path)) as db:
        for event, decision in second:
            trial = event["trial_id"]
            if rows[trial]["first"]["signal_sha256"] == decision["signal_sha256"]:
                raise ValueError("reused first-attempt signal")
            rows[trial]["second"] = decision
            rows[trial]["action"] = record(db, event, 2)
    with closing(open_log(path)) as db:
        before = db.execute("SELECT count(*) FROM attempts WHERE action IS NOT NULL").fetchone()[0]
        replay = json.loads(child("engram.downstream", directory).stdout)["events"]
        if replay != [event for event, _ in second]:
            raise ValueError("redelivered archive decisions changed")
        for event in replay:
            if record(db, event, 2) is not None:
                raise ValueError("duplicate resend emitted an action")
            rows[event["trial_id"]]["replayed_new_actions"] = 0
        after = db.execute("SELECT count(*) FROM attempts WHERE action IS NOT NULL").fetchone()[0]
        if after != before or after != sum(row["action"] is not None for row in rows.values()):
            raise ValueError("replay changed persisted action count")


def pilot(out, temp, archive_report, calibration, original_wave, sender_key):
    archive = archive_report.parent / json.loads(archive_report.read_bytes())["archive_directory"]
    first = consume(archive)
    pin = Path(__file__).resolve().parents[1] / "docs/paired-packet-retry-fixture.json"
    if first["archive_sha256"] != json.loads(pin.read_bytes())["file_bank_sha256"]:
        raise ValueError("wrong original archive")
    event = first["events"][9]
    row = decode(calibration, [original_wave])[0]
    if ((event["session_id"], event["trial_id"], event["delivery_status"]) != (PILOT, TRIAL, "retry")
            or row["readings"] != {"first": "left", "last": "right"}):
        raise ValueError("original cold request or its simulated signal differs")
    intended = next(r["report"] for r in sender_key["trials"] if r["trial"] == TRIAL)
    ledger = {}
    for i, mode in enumerate(("clear", "conflict", "missing")):
        dbpath = temp / (mode + ".sqlite")
        with closing(open_log(dbpath)) as db:
            initial = record(db, event, 1)
        rows = {TRIAL: dict(first=dict(readings=row["readings"], signal_sha256=signal_digest(original_wave),
                                       status="retry", action=None), action=initial)}
        wave = transmit(LABEL.index(intended), [941, 58, 2, i], mode)
        second = decisions(out / mode, PILOT, [TRIAL], [wave], calibration, 2)
        apply_resends(dbpath, out / mode, second, rows)
        ledger[mode] = dict(trial_id=TRIAL, session_id=PILOT, **rows[TRIAL])
    return ledger, {TRIAL: intended}


def batch(out, temp, calibration):
    ids = [f"b{i:03d}" for i in range(N)]
    bits = np.random.default_rng(SEED).permutation([0, 1] * (N // 2)).tolist()
    sender = dict(zip(ids, bits))
    waves = [transmit(sender[t], [SEED, i, 1], "batch") for i, t in enumerate(ids)]
    first = decisions(out / "first", BATCH, ids, waves, calibration, 1)
    rows, pending, next_waves = {}, [], []
    dbpath = temp / "batch.sqlite"
    with closing(open_log(dbpath)) as db:
        for i, (event, decision) in enumerate(first):
            trial = event["trial_id"]
            rows[trial] = dict(first=decision, action=record(db, event, 1))
            if event["delivery_status"] == "retry":
                pending.append(trial)
                next_waves.append(transmit(sender[trial], [SEED, i, 2], "batch"))
    if pending:
        second = decisions(out / "second", BATCH, pending, next_waves, calibration, 2)
        apply_resends(dbpath, out / "second", second, rows)
    return rows, {t: LABEL[b] for t, b in sender.items()}


def predict(kind, out, archive_report=None):
    # Only known calibration codes train receiver(); test intentions stay at the simulated sender.
    _, sender_key, capture = fixture()
    batches = groups(capture["green_left"], capture["green_right"])
    def extract(i):
        events, end = batches[i]
        return waveform(capture, events[0][0] - 100, end)
    calibration = [extract(i) for i in range(CAL)]
    with TemporaryDirectory() as tmp:
        if kind == "pilot":
            if not archive_report:
                raise ValueError("pilot requires the upstream cold archive report")
            ledger, references = pilot(out, Path(tmp), archive_report, calibration, extract(CAL+9), sender_key)
        else:
            ledger, references = batch(out, Path(tmp), calibration)
    save(out / "references.json", references)
    # One original per line for independent re-scoring.
    data = b"".join((json.dumps({"id": k, **v}, separators=(",", ":")) + "\n").encode() for k, v in ledger.items())
    atomic_write(out / "decisions.jsonl", data)
    receipt = {name: digest(out / name) for name in ("decisions.jsonl", "references.json")}
    save(out / "receipt.json", receipt)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("pilot", "batch"))
    cli.add_argument("output", type=Path)
    cli.add_argument("--archive-report", type=Path)
    args = cli.parse_args()
    predict(args.stage, args.output, args.archive_report)
