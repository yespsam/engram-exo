"""Seal interrupted synthetic sessions, then verify both against the published receipt."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from source_memory.paired_fixture import synthetic_capture
from tools.active_send import TRAIN, save
from tools.paired_packet_demo import digest
from tools.paired_recall_inputs import capture_digests, load, pulse_intervals
from tools.paired_recall_interrupt_page import SEEDS, run_pages
from tools.paired_recall_page import INTERVAL_MS
from tools.simulated_nor_bench import require
from tools.simulated_paired_recall import receiver

FILES = ("manifest.json", "private/key.json", "private/study.json", "observation.json",
         "restored/manifest.json", "restored/private/key.json")


def partial_capture(folder, seed):
    manifest = load(folder/"manifest.json")
    edges = load(folder/"observation.json")["edges"]
    prefix = dict(manifest, trials=manifest["trials"][:51])
    cap = synthetic_capture(prefix, TRAIN.tolist()+[0, 1, 0], seed=seed)
    first = int(np.flatnonzero(cap["green_left"] | cap["green_right"])[0])
    pad = edges[0][0]//4 - first
    count = edges[-1][0]//4 + 1
    require(pad >= 0 and pad < count <= pad+len(cap["uv"]), "invalid partial capture length")
    cap["uv"] = np.pad(cap["uv"][:count-pad], ((pad, 0), (0, 0)))
    cap["sample"] = np.arange(count)
    for name in ("green_left", "green_right"):
        cap[name] = np.pad(cap[name][:count-pad], (pad, 0))
        cap[name][-1] = 0  # the page extinguished the interrupted flash
    np.savez_compressed(folder/"capture.npz", **cap)


def seals(base):
    receipt = {}
    for case in SEEDS:
        folder = base/case
        receipt[case] = dict(files={p: digest(folder/p) for p in FILES},
                             capture_arrays=capture_digests(folder/"capture.npz"))
    return receipt


def check_optics(folder, log, edges):
    require(len(edges) == 50*22+2, "unexpected optical trace length")
    spans = [[], []]
    for i in range(0, len(edges), 2):
        (on, lights), (off, dark) = edges[i:i+2]
        row, flash = divmod(i//2, 11)
        expected = "11" if flash == 10 else ("10" if log["trials"][row]["green_left"][flash] else "01")
        require(lights == expected and dark == "00" and on % 4 == off % 4 == 0, "display order differs")
        require(off-on == (128 if row == 50 else 252), "unexpected optical width")
        for channel, level in enumerate(lights):
            if level == "1":
                skew = int(channel == 1 and lights == "11")
                spans[channel].append((on//4+skew, off//4+skew))
    with np.load(folder/"capture.npz", allow_pickle=False) as cap:
        require(cap["origin"].item() == "synthetic" and cap["session"].item() == log["session"]
                and cap["rate_hz"].item() == 250 and len(cap["uv"]) == len(cap["sample"]) == edges[-1][0]//4+1
                and np.array_equal(cap["sample"], np.arange(len(cap["uv"]))), "partial capture not aligned")
        for name, expected in zip(("green_left", "green_right"), spans):
            require(pulse_intervals(cap[name]) == expected, "capture and interrupted display differ")


def audit_case(case, folder, seal):
    obs, log, key = (load(folder/p) for p in ("observation.json", "manifest.json", "private/key.json"))
    study = load(folder/"private/study.json")
    before = obs["before"]
    require(before == dict(progress="回忆 3 / 12", hidden=False, buttons=0, lit=1,
                           time_ms=obs["edges"][-2][0]+128, status="in_progress")
            and before["time_ms"] == obs["edges"][-1][0], "input was outside the active test flash")
    events = [["Escape", True, False]] if case == "escape" else [
        ["visibilitychange", True, True], ["visibilitychange", True, False]]
    require(obs["events"] == events and not obs["page_errors"], "native interruption event differs")
    require(obs["outcome"] == obs["restored_outcome"] == "本场已中断" and
            obs["status"] == log["status"] == key["status"] == "interrupted", "lost interrupted state")
    for name in ("manifest.json", "private/key.json"):
        require(seal["files"][name] == seal["files"]["restored/"+name], "same-tab export changed")
    require(log["origin"] == key["origin"] == "synthetic" and key["session"] == log["session"]
            and key["study_id"] == study["study_id"] and key["studied_at"] == study["completed_at"]
            and key["started_at"]-key["studied_at"] == INTERVAL_MS, "session or study differs")
    ids = [r["trial"] for r in log["trials"]]
    require(len(ids) == len(set(ids)) == 60 and ids[48:] == [r["trial"] for r in key["trials"]]
            and all(set(r) == {"trial", "green_left"} for r in log["trials"]), "blind plan differs")
    check_optics(folder, log, obs["edges"])
    rows = key["trials"]
    for i, expected in enumerate(("left", "right")):
        row = rows[i]
        require(row["report"] == expected and row["send_end_ms"] == obs["edges"][(48+i)*22+20][0]
                and row["send_end_ms"] < row["report_ms"] < before["time_ms"], "saved confirmation differs")
    require(all(r["feedback_ms"] is None for r in rows)
            and all(r[k] is None for r in rows[2:] for k in ("send_end_ms", "report_ms", "report")),
            "unfinished or unstarted attempt counted as completed")
    with TemporaryDirectory(dir=folder) as tmp:
        pred, packets = Path(tmp)/"predictions.json", Path(tmp)/"packets.asend.jsonl"
        rejected = receiver(folder/"manifest.json", folder/"capture.npz", pred, packets)
        diagnostic = rejected.stderr.decode().splitlines()[-1]
        require(rejected.returncode != 0 and not rejected.stdout and not list(Path(tmp).iterdir())
                and diagnostic == "ValueError: Invalid or interrupted blind display log", "incorrect rejection")
        return dict(session=log["session"], origin=log["origin"], status=log["status"], trigger=obs["events"],
                    saved_confirmations=[r["trial"] for r in rows if r["report_ms"] is not None],
                    finished_calibrations=48, interrupted_trial=ids[50], unstarted_tests=len(rows[3:]),
                    partial_flash_samples=(obs["edges"][-1][0]-obs["edges"][-2][0])//4,
                    same_tab_exports_identical=True, complete_deliveries=0, receiver_exit=rejected.returncode,
                    diagnostic=diagnostic, stdout_bytes=len(rejected.stdout),
                    predictions_written=pred.exists(), packets_written=packets.exists())


def score(base, reference):
    seal = load(reference)
    require((base/"receipt.json").read_bytes() == reference.read_bytes() and seals(base) == seal,
            "interruption inputs differ from the independent seal")
    cases = {name: audit_case(name, base/name, seal[name]) for name in SEEDS}
    require(len({r["session"] for r in cases.values()}) == len(SEEDS), "duplicate interrupted sessions")
    save(base/"score.json", dict(passed=True, receipt_sha256=digest(reference), cases=cases))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    subs = cli.add_subparsers(dest="action", required=True)
    for stage in ("prepare", "score"):
        sub = subs.add_parser(stage)
        sub.add_argument("base", type=Path)
        if stage == "score":
            sub.add_argument("reference", type=Path)
    args = cli.parse_args()
    if args.action == "prepare":
        run_pages(args.base)
        for case, seed in SEEDS.items():
            partial_capture(args.base/case, seed)
        save(args.base/"receipt.json", seals(args.base))
    else:
        score(args.base, args.reference)
