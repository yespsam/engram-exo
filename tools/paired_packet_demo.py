"""Exercise the synthetic paired-send archive and scorer across distinct processes."""
import argparse
from array import array
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np

from engram.active_packet import decode_sidecar
from engram.cartridge import Recording, atomic_write, encode
from engram.packet_bank import FILES, write_members
from source_memory.paired_send import CAL, groups
from tools.active_send import save

# Fixed logical time for a reproducible synthetic fixture.
STAMP = "2000-01-01T00:00:00Z"
CELLS = ("correct_recall_delivered", "correct_recall_misdelivered",
         "wrong_recall_delivered", "wrong_recall_changed_to_studied")


def command(module, *args):
    return subprocess.check_output([sys.executable, "-m", module, *map(str, args)])


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def demo(scratch, out, *, frozen=False):
    fixture = scratch / "fixture"
    fixture_args = ["--frozen"] if frozen else []
    command("source_memory.paired_fixture", fixture, "--inputs-only", *fixture_args)
    pred, ledger, wave = (scratch / n for n in ("predictions.json", "packets.asend.jsonl", "waveform.exo"))
    capture = fixture / "capture.npz"
    prediction_hash = command("source_memory.paired_send", fixture / "manifest.json", pred,
                              "--capture", capture, "--packets", ledger, "--policy", "agreement",
                              "--subject-id", "synthetic", "--timestamp-utc", STAMP).decode().strip()
    if prediction_hash != digest(pred):
        raise ValueError("blind prediction digest differs")
    receipt = scratch / "receipt.json"
    save(receipt, dict(predictions_sha256=prediction_hash, packets_sha256=digest(ledger)))
    with np.load(capture, allow_pickle=False) as recording:
        events, end = groups(recording["green_left"], recording["green_right"])[CAL]
        start = events[0][0] - 50
        channel = recording["channels"].tolist().index("P7")
        samples = array("f", recording["uv"][start:end, channel])
        atomic_write(wave, encode(Recording(0, "paired-fixture:P7:t49", 250, samples, [])))
    image, device, cold = (scratch / n for n in ("archive.nor", "spi.bin", "readback.nor"))
    command("engram.packet_bank", "write", wave, ledger, image, "--created-at", STAMP)
    command("chip.spi", "write", image, "--file-bank", device)
    command("chip.spi", "read", cold, "--file-bank", device)
    restored = scratch / "restored"
    command("engram.packet_bank", "read", cold, restored)
    if digest(image) != digest(cold) or (restored / FILES[0]).read_bytes() != wave.read_bytes():
        raise ValueError("cold bank or waveform differs")
    recorded = json.loads(receipt.read_bytes())
    key = fixture / "key.json"
    baseline = json.loads(command("tools.paired_memory_score", pred, key, "--prediction-sha256",
                                  recorded["predictions_sha256"]))
    checked = scratch / "scored.asend.jsonl"
    scored = json.loads(command("tools.paired_memory_score", pred, key, "--prediction-sha256",
                                recorded["predictions_sha256"], "--packets", restored / FILES[1],
                                "--packets-sha256", recorded["packets_sha256"], "--export-packets", checked))
    retry_fields = {}
    if not frozen:
        conflict = json.loads(pred.read_bytes())["trials"][9]
        recovered = decode_sidecar((restored / FILES[1]).read_bytes())[9]
        if (conflict["readings"] != {"first": "left", "last": "right"}
                or recovered["trial_id"] != conflict["trial"]
                or (recovered["intent_label"], recovered["delivery_status"]) != ("unknown", "retry")):
            raise ValueError("planted conflict did not survive the cold read as a retry")
        retry_fields["retry_trial"] = dict(
            trial_id=recovered["trial_id"], readings=conflict["readings"],
            intent_label=recovered["intent_label"], delivery_status=recovered["delivery_status"],
        )
    if digest(checked) != recorded["packets_sha256"]:
        raise ValueError("scorer export differs from the sealed packets")
    summary = scratch / "summary.json"
    save(summary, dict(origin="synthetic", session=scored["session"], attempts=scored["attempts"],
                       model_version=scored["model_version"], packet_status=scored["packet_status"],
                       **retry_fields,
                       complete=scored["complete"], missing=scored["missing"],
                       error_cells={c: scored[c] for c in CELLS}, baseline_error_cells={c: baseline[c] for c in CELLS},
                       **recorded, file_bank_sha256=digest(cold), waveform_scope="first test trial P7",
                       manifest_sha256=digest(restored / FILES[2])))
    reference = "paired-packet-fixture.json" if frozen else "paired-packet-retry-fixture.json"
    expected = Path(__file__).resolve().parents[1] / "docs" / reference
    if summary.read_bytes() != expected.read_bytes():
        raise ValueError(f"generated synthetic score or archive digests differ from {reference}")
    paths = [*(restored / name for name in FILES), pred, receipt, cold, key, summary]
    write_members(out, [p.read_bytes() for p in paths], names=[p.name for p in paths])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output", type=Path)
    cli.add_argument("--frozen", action="store_true", help="reproduce the 03ac fixture from 80ce03a")
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        demo(Path(tmp), args.output, frozen=args.frozen)
    print(args.output / "summary.json")
