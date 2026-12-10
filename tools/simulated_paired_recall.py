"""Run and independently score the synthetic paired recall UI, receiver and file-SPI bench."""
import argparse
from array import array
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from chip import spi
from engram.active_packet import decode_sidecar
from engram.cartridge import Recording, atomic_write, encode
from engram.packet_bank import FILES, manifest_bytes
from source_memory.paired_send import groups
from tools.active_send import save
from tools.paired_packet_demo import CELLS, digest
from tools.paired_recall_inputs import build_capture, capture_digests, load, verify_edges
from tools.paired_recall_page import INTERVAL_MS, ROOT, STUDY_EPOCH, run_pages
from tools.simulated_nor_bench import (OFF_NS, compare, disconnect, file_spi, fresh_bank, module,
                                       require, restore, succeeded)


@dataclass(frozen=True)
class SessionPlan:
    study_epoch: int
    study_seed: int
    recall_seed: int
    noise_seed: int
    timestamp: str


INITIAL = SessionPlan(STUDY_EPOCH, 74101, 74201, 519, "2000-01-02T09:00:00Z")
RETEST = SessionPlan(946972800000, 76101, 76201, 76103, "2000-01-05T09:00:00Z")
INITIAL_STUDY = ROOT/"docs/paired-recall-retest/initial-study.json"
EXPECTED = dict(zip(CELLS, (3, 3, 2, 2)))
INPUTS = ("private/study.json", "private/key.json", "private/page-trace.json", "receiver/manifest.json",
          "blind/predictions.json", "blind/packets.asend.jsonl", "blind/waveform.exo")


def channels(predictions):
    def hash_lane(outputs):
        raw = json.dumps(outputs, separators=(",", ":"), ensure_ascii=True).encode("ascii")
        return sha256(raw).hexdigest()
    trials = predictions["trials"]
    out = {"eeg": hash_lane([[r["trial"], r["decoded"]] for r in trials])}
    for name in ("eye", "pre"):
        out[name] = hash_lane([[r["trial"], r["controls"][name]] for r in trials])
    return out


def receiver(manifest, capture, pred, packets, timestamp=INITIAL.timestamp):
    return module("source_memory.paired_send", manifest, pred, "--capture", capture,
                  "--packets", packets, "--policy", "ten", "--subject-id", "synthetic", "--timestamp-utc", timestamp)


def negative_markers(base, cap, timestamp):
    l, r = cap["green_left"], cap["green_right"]
    end = groups(l, r)[0][1]
    failures = {}
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for fault in ("end_skew_4", "extra_pulse"):
            bad = dict(cap)
            if fault == "end_skew_4":
                altered = r.copy()
                altered[end+1:end+64] = 0
                altered[end+4:end+67] = 1
                bad["green_right"] = altered
            else:
                altered = l.copy()
                require(not np.any(altered[-140:-77] | r[-140:-77]), "extra pulse overlaps an event")
                altered[-140:-77] = 1
                bad["green_left"] = altered
            path, pred, packets = (tmp/(fault+s) for s in (".npz", ".json", ".jsonl"))
            np.savez_compressed(path, **bad)
            result = receiver(base/"receiver/manifest.json", path, pred, packets, timestamp)
            message = result.stderr.decode().splitlines()[-1] if result.stderr else ""
            require(result.returncode != 0 and not result.stdout and not pred.exists() and not packets.exists()
                    and message.startswith("ValueError:") and any(s in message for s in ("interval", "marker")),
                    f"invalid optical capture was not correctly rejected: {message}")
            failures[fault] = dict(exit=result.returncode, stdout_bytes=len(result.stdout), diagnostic=message)
    return failures


def scorer(pred, key, ledger, files, *options):
    return module("tools.paired_memory_score", pred, key, "--packets", ledger,
                  "--prediction-sha256", files["blind/predictions.json"],
                  "--key-sha256", files["private/key.json"],
                  "--packets-sha256", files["blind/"+FILES[1]], *options)


def negative_scores(base, files):
    faults = {}
    pred, key = base/"blind/predictions.json", base/"private/key.json"
    for name, original, diagnostic in (
            ("prediction_one_byte", pred, "Prediction file differs from the recorded digest"),
            ("key_one_byte", key, "Scoring key differs from the recorded digest")):
        with TemporaryDirectory() as tmp:
            altered, results, packets = (Path(tmp)/n for n in ("altered.json", "results.json", "export.jsonl"))
            raw = original.read_bytes()
            require(raw.startswith(b'{\n '), "expected indented JSON")
            altered.write_bytes(raw[:2] + b'\t' + raw[3:])
            run = scorer(altered if original == pred else pred, altered if original == key else key,
                         base/"blind"/FILES[1], files, "--results", results, "--export-packets", packets)
            message = run.stderr.decode().splitlines()[-1]
            require(run.returncode and not run.stdout and not results.exists() and not packets.exists()
                    and message.endswith(": error: " + diagnostic), f"incorrect rejection: {message}")
            faults[name] = dict(exit=run.returncode, diagnostic=message, stdout_bytes=len(run.stdout),
                                results_written=results.exists(), packets_written=packets.exists())
    return faults


def study_pair(base):
    # This protocol reference contains only the identity and digest of the initial study.
    initial = load(INITIAL_STUDY)
    study = load(base/"private/study.json")
    current = dict(session=load(base/"receiver/manifest.json")["session"], study_id=study["study_id"],
                   study_sha256=digest(base/"private/study.json"), completed_at=study["completed_at"])
    for field in ("study_id", "study_sha256", "session"):
        require(current[field] != initial[field], f"retest reused initial {field}")
    require(current["completed_at"] == RETEST.study_epoch + 24_000 and
            current["completed_at"]//86_400_000 > (initial["completed_at"]+INTERVAL_MS)//86_400_000,
            "retest was not learned on the registered later day")
    require(load(base/"private/page-trace.json")["study_sha256"] == current["study_sha256"],
            "study differs from the file loaded on recall day")
    return dict(initial=initial, retest=current)


def prepare(base, plan=INITIAL):
    run_pages(base, study_epoch=plan.study_epoch, study_seed=plan.study_seed, recall_seed=plan.recall_seed)
    provenance = {"studies": study_pair(base)} if plan == RETEST else {}
    optics = build_capture(base, seed=plan.noise_seed)
    blind = base/"blind"
    pred, packets = blind/"predictions.json", blind/FILES[1]
    manifest, capture = base/"receiver/manifest.json", base/"receiver/capture.npz"
    pin = succeeded(receiver(manifest, capture, pred, packets, plan.timestamp)).stdout.decode().strip()
    require(pin == digest(pred), "receiver digest differs from saved predictions")
    with np.load(capture, allow_pickle=False) as cap:
        idx = cap["channels"].tolist().index("P8")
        wave = Recording(0, "paired-recall:P8", 250, array("f", cap["uv"][:, idx]), [])
        atomic_write(blind/FILES[0], encode(wave))
        bad = negative_markers(base, cap, plan.timestamp)
    files = {n: digest(base/n) for n in INPUTS}
    bad.update(negative_scores(base, files))
    save(base/"receipt.json", dict(origin="synthetic", session=load(manifest)["session"],
         files=files, capture_arrays=capture_digests(capture), receiver_sha256=pin,
         lane_sha256=channels(load(pred)), optics=optics, rejected=bad, **provenance))


def verify_receipt(base, ref):
    receipt = load(ref)
    require((base/"receipt.json").read_bytes() == ref.read_bytes(), "receipt differs from public seal")
    require(set(receipt["files"]) == set(INPUTS), "incomplete file roster")
    require(receipt["capture_arrays"] == capture_digests(base/"receiver/capture.npz"), "capture differs from seal")
    for name, pin in receipt["files"].items():
        require(digest(base/name) == pin, f"{name} differs from seal")
    require(receipt["lane_sha256"] == channels(load(base/"blind/predictions.json"))
            and receipt["receiver_sha256"] == receipt["files"]["blind/predictions.json"], "lane seal differs")
    return receipt


def grade(base, receipt, ledger):
    return json.loads(succeeded(scorer(base/"blind/predictions.json", base/"private/key.json",
                                       ledger, receipt["files"])).stdout)


def check_trials(base, receipt, timestamp):
    key, pred = load(base/"private/key.json"), load(base/"blind/predictions.json")
    study = load(base/"private/study.json")
    actual = {r["word"]: r["studied"] for r in study["items"]}
    pkts = decode_sidecar((base/"blind"/FILES[1]).read_bytes())
    require(key["origin"] == pred["origin"] == "synthetic" and key["study_id"] == study["study_id"]
            and key["session"] == pred["session"] == receipt["session"], "wrong session or study")
    require(key["studied_at"] == study["completed_at"] and key["started_at"]-key["studied_at"] == INTERVAL_MS
            and len(pkts) == len(pred["trials"]) == len(key["trials"]) == len(actual) == 12, "invalid session")
    cells = []
    opposite = {"right": "left", "left": "right"}
    for i, (r, p, pkt) in enumerate(zip(key["trials"], pred["trials"], pkts)):
        studied = actual[r["word"]]
        # Independent expected cell roster, numbered by the page's test order.
        cell = (0, 1, 2, 3, 0, 1, 2, 3, 0, 1, 2, 3)[i]
        report = studied if cell < 2 else opposite[studied]
        decoded = report if cell in (0, 2) else opposite[report]
        require(r["trial"] == p["trial"] == pkt["trial_id"] and r["studied"] == studied
                and r["report"] == (None if i == 10 else report) and r["send_end_ms"] < r["report_ms"]
                and r["feedback_ms"] is None and p["decoded"] == (None if i == 11 else decoded),
                f"implant disagrees on test {i+1}")
        require(pkt["timestamp_utc"] == timestamp and pkt["source"] == "synthetic_fixture"
                and pkt["intent_label"] == (p["decoded"] or "unknown"),
                "cold packet direction or source mismatch")
        cells.append(dict(test=i+1, trial=r["trial"], result="missing_report" if i == 10 else
                          "missing_signal" if i == 11 else CELLS[cell]))
    return cells


def power_cycle(base, timestamp, *, packet_count=12):
    blind = base/"blind"
    with TemporaryDirectory(dir=base) as tmp:
        folder = Path(tmp)
        image, device, cold = folder/"source.nor", fresh_bank(folder, "recall"), base/"cold.nor"
        wave, packets = blind/FILES[0], blind/FILES[1]
        manifest = folder/FILES[2]
        atomic_write(manifest, manifest_bytes(wave.read_bytes(), packets.read_bytes(), timestamp))
        succeeded(module("engram.packet_bank", "write", wave, packets, image, "--created-at", timestamp))
        succeeded(file_spi("check-blank", None, device))
        succeeded(file_spi("write", image, device))
        with spi.file_chip(device, True) as model:
            require(model.transfer([0x05, 0])[1] == 0, "chip not idle at host shutdown")
            power = restore(model, disconnect(model))
        succeeded(file_spi("read", cold, device))
        comparison = compare(image, cold, 0)
        verify = json.loads(succeeded(module("engram", "packet-verify", cold, "--sidecar", packets,
                                            "--manifest", manifest)).stdout)
        require(verify["verified"] and verify["layout"] == "ASB0" and verify["packet_count"] == packet_count
                and verify["waveform_sha256"] == digest(wave) and verify["packets_sha256"] == digest(packets),
                "cold ASB0 packet verification failed")
        # The public CLI deliberately creates its export in a new directory.
        restored = folder/"restored"
        succeeded(module("engram.packet_bank", "read", cold, restored))
        for name, src in zip(FILES, (wave, packets, manifest)):
            require((restored/name).read_bytes() == src.read_bytes(), f"cold {name} differs")
        save(base/"cold-verification.json", verify)
        atomic_write(base/"cold-packets.asend.jsonl", (restored/FILES[1]).read_bytes())
        return dict(**power, cmp_exit=comparison, image_sha256=digest(cold), packets_sha256=digest(packets),
                    waveform_sha256=digest(wave), manifest_sha256=digest(manifest), packet_count=verify["packet_count"])


def score(base, ref, plan=INITIAL):
    receipt = verify_receipt(base, ref)
    require(("studies" in receipt) == (plan == RETEST), "wrong session plan for this seal")
    if plan == RETEST:
        require(study_pair(base) == receipt["studies"], "study identities differ from seal")
    key = load(base/"private/key.json")
    with np.load(base/"receiver/capture.npz", allow_pickle=False) as cap:
        require(verify_edges(load(base/"receiver/manifest.json"), key, load(base/"private/page-trace.json"),
                             cap) == receipt["optics"], "optical audit differs from sealed capture")
    graded = grade(base, receipt, base/"blind"/FILES[1])
    cases = check_trials(base, receipt, plan.timestamp)
    require({k: graded[k] for k in CELLS} == EXPECTED and graded["missing"] == {"report": 1, "decoded": 1}
            and graded["complete"] == 10 and graded["retention_hours"] == INTERVAL_MS/3_600_000
            and all(r["scored"] == 10 for r in graded["paired_controls"].values()), "score differs from implant")
    power = power_cycle(base, plan.timestamp)
    require(power["off_ns"] >= OFF_NS and grade(base, receipt, base/"cold-packets.asend.jsonl") == graded,
            "cold packet score or power interval differs")
    save(base/"results.json", dict(passed=True, study_id=key["study_id"], studied_at=key["studied_at"],
         recall_started_at=key["started_at"], elapsed_ms=key["started_at"]-key["studied_at"], score=graded,
         trial_checks=cases, power=power, receipt_sha256=digest(ref)))


def compare_run(base, expected):
    current, frozen = load(base/"results.json"), load(expected)
    for result in (current, frozen):
        require(result["power"].pop("off_ns") >= OFF_NS, "supply cut shorter than five seconds")
    require(current == frozen, "replayed results differ from published results")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="stage", required=True)
    for name in ("prepare", "score", "compare"):
        sub = subs.add_parser(name)
        sub.add_argument("base", type=Path)
        if name != "compare":
            sub.add_argument("--retest", action="store_true", help="use the independent later study day")
        if name != "prepare":
            sub.add_argument("reference", type=Path)
    args = cli.parse_args()
    if args.stage == "prepare":
        prepare(args.base, RETEST if args.retest else INITIAL)
    elif args.stage == "score":
        score(args.base, args.reference, RETEST if args.retest else INITIAL)
    else:
        compare_run(args.base, args.reference)
