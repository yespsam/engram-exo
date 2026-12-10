"""Matched synthetic recall captures under neutral, leftward and rightward physical interference."""
import argparse
from collections import Counter
from contextlib import ExitStack
from datetime import date
from itertools import combinations
from pathlib import Path

import numpy as np

from source_memory.paired_send import CAL, groups
from tools.active_send import save
from tools.paired_packet_demo import digest
from engram.active_packet import decode_sidecar
from engram.paired_packets import paired_sidecar
from tools.paired_probe_capture import classify, collect
from tools.paired_recall_inputs import capture_digests, load
from tools.paired_recall_page import ROOT
from tools.paired_reverse_audit import (CAP, KEY, LOG, PKT, PRED, STUDY, TRACE, WAVE, archive,
                                        original, validate_reports, verify_phase)
from tools.reverse_audit_capture import AuditSchedule, INITIAL, PERIOD, REPLICATION, calibration_and_checks
from tools.simulated_nor_bench import module, require, succeeded
from tools.simulated_paired_recall import compare_run


PUBLIC = ROOT / "docs/paired-bias-probe"
BATCHES = {"initial": (date(2000, 1, 13), 80000), "replication": (date(2000, 1, 16), 81000)}
ARMS = {"neutral": 0, "left": -5, "right": 5}


def schedules(base):
    for batch, (day, seed) in BATCHES.items():
        for arm, bias in ARMS.items():
            relative = Path(batch) / arm
            yield batch, arm, base / relative, AuditSchedule(
                day, seed+101, seed+201, seed+301, seed+401, PUBLIC / relative, bias)


def verify_identity(base):
    # Hash private files without using their contents for selection.
    ids, sessions, pins = set(), set(), set()
    for previous in (INITIAL, REPLICATION):
        seal = load(previous.public / "original/receipt.json")
        pins.add(seal["files"][STUDY])
        sessions.add(seal["session"])
    for batch in BATCHES:
        folders = [base / batch / arm / "original" for arm in ARMS]
        for name in (STUDY, KEY, LOG, TRACE, "private/prompts.json"):
            require(len({digest(folder / name) for folder in folders}) == 1, f"{batch} unmatched {name}")
        study = load(folders[0] / STUDY)
        session = load(folders[0] / LOG)["session"]
        pin = digest(folders[0] / STUDY)
        require(study["study_id"] not in ids and session not in sessions and pin not in pins, "study reused")
        ids.add(study["study_id"])
        sessions.add(session)
        pins.add(pin)


def optical_blocks(capture, numbers):
    flashes = groups(capture["green_left"], capture["green_right"])
    require(len(flashes) == len(numbers) == len(set(numbers)), "bad optical block count or duplicate visit")
    index = {}
    for number, (events, _) in zip(numbers, flashes):
        begin = events[0][0] - 100
        require(0 <= begin <= len(capture["sample"])-PERIOD, "optical block outside capture")
        index[number] = begin, events
    return index


def check_delta(reference, other, events, amplitude):
    require(reference.shape == other.shape and
            np.array_equal(np.isnan(reference), np.isnan(other)), "shape or missing-signal mask changed")
    expected = np.zeros(reference.shape, dtype=np.int8)
    for at, side in events:
        expected[at+45:at+75, :8:2] = amplitude * (2*side-1)
        expected[at+45:at+75, 1:8:2] = -amplitude * (2*side-1)
    untouched = expected == 0
    require(np.array_equal(reference[untouched], other[untouched], equal_nan=True),
            "background changed outside the registered intervention")
    diff = other[~untouched].astype(float) - reference[~untouched].astype(float)
    require(np.allclose(diff, expected[~untouched], rtol=0, atol=2e-6), "wrong physical intervention")


def verify_matched_waveforms(batch_dir, phase):
    verified = {}
    with ExitStack() as stack:
        captures, blocks, waves = {}, {}, {}
        for arm in ARMS:
            folder = batch_dir / arm / phase
            cap = stack.enter_context(np.load(folder / CAP, allow_pickle=False))
            captures[arm] = {k: cap[k] for k in cap.files if k != "uv"}
            waves[arm] = cap["uv"]
            numbers = (list(range(1-CAL, 13)) if phase == "original"
                       else list(range(13, 17)))
            blocks[arm] = optical_blocks(captures[arm], numbers)
        for arm_a, arm_b in combinations(ARMS, 2):
            a, b = captures[arm_a], captures[arm_b]
            for key in ("session", "origin", "channels", "rate_hz", "unit", "sample"):
                require(np.array_equal(a[key], b[key]), "unmatched acquisition clocks or metadata")
            first_a = min(v[0] for v in blocks[arm_a].values())
            first_b = min(v[0] for v in blocks[arm_b].values())
            require(first_a == first_b and np.array_equal(waves[arm_a][:first_a], waves[arm_b][:first_b]),
                    "unmatched leading dark period")
            common = sorted(blocks[arm_a].keys() & blocks[arm_b].keys())
            for n in common:
                begin, events = blocks[arm_a][n]
                other, _ = blocks[arm_b][n]
                x, y = slice(begin, begin+PERIOD), slice(other, other+PERIOD)
                for marker in ("green_left", "green_right"):
                    require(np.array_equal(a[marker][x], b[marker][y]), "unmatched optical positions")
                bias = ARMS[arm_b]-ARMS[arm_a] if phase == "probe" or (n > 0 and n % 2 == 0) else 0
                check_delta(waves[arm_a][x], waves[arm_b][y], [(at-begin, side) for at, side in events], bias)
            verified[f"{arm_a}/{arm_b}"] = len(common)
    return verified


def probe_seal(folder, plan):
    phase = folder/"probe"
    files = (LOG, TRACE, WAVE, PKT, PRED, "instructions.json", "verdict.json", "receiver/decode-manifest.json")
    return dict(original_receipt_sha256=digest(plan.public/"original/receipt.json"),
                files={f: digest(phase/f) for f in files},
                capture_arrays={f: capture_digests(phase/f) for f in (CAP, "receiver/decode-capture.npz")})


def probe(folder, plan):
    verify_phase(folder, "original", plan)
    first, follow = folder/"original", folder/"probe"
    log = load(first/LOG)
    collect(follow, log["session"], plan)
    new = load(follow/LOG)["trials"]
    require({r["trial"] for r in new}.isdisjoint(r["trial"] for r in log["trials"]), "probe reused an original ID")
    calibration_and_checks(first, follow)
    succeeded(module("tools.paired_probe_capture", follow/"receiver/decode-manifest.json",
                     follow/"receiver/decode-capture.npz", follow/"blind", plan.packet_stamp(reverse=True)))
    verdict = classify(load(follow/"instructions.json"), load(follow/PRED), decode_sidecar((follow/PKT).read_bytes()))
    save(follow/"verdict.json", verdict)
    save(follow/"receipt.json", probe_seal(folder, plan))


def open_arm(folder, plan):
    first, follow = folder/"original", folder/"probe"
    study = load(first/STUDY)
    session = load(first/LOG)["session"]
    confirmations = validate_reports(first, study, session, "original", plan)
    power, segments, packets = archive(folder, plan, followup="probe")
    for phase, batch, stamp in ((first, packets[:12], plan.packet_stamp(reverse=False)),
                                (follow, packets[12:], plan.packet_stamp(reverse=True))):
        require((phase/PKT).read_bytes() == paired_sidecar(load(phase/PRED), "synthetic", stamp,
                                                          "agreement", test_count=len(batch)),
                "sealed packets differ from blind predictions")
    flag = classify(load(follow/"instructions.json"), load(follow/PRED), packets[12:])
    require(flag == load(follow/"verdict.json"), "cold probe flag differs from the blind decision")
    require(list(confirmations) == [p["trial_id"] for p in packets[:12]], "cold recall roster differs from the key")
    rows, wrong, missing_report, missing_signal = [], [], [], []
    comparable = 0
    for n, packet in enumerate(packets[:12], 1):
        label, status = packet["intent_label"], packet["delivery_status"]
        report = confirmations[packet["trial_id"]]["report"]
        if report is None:
            missing_report.append(n)
        if status == "unknown":
            missing_signal.append(n)
        if status == "delivered" and report is not None:
            comparable += 1
            if label != report:
                wrong.append(n)
        rows.append(dict(number=n, trial=packet["trial_id"], original_label=label, status=status, report=report))
    counts = Counter(r["status"] for r in rows)
    states = {s:counts[s] for s in ("delivered", "retry", "unknown")}
    return dict(study_id=study["study_id"], session=session, verdict=flag["verdict"], probes=flag["probes"],
                original_states=states, comparable=comparable, opposite_trials=wrong,
                matching_deliveries=comparable-len(wrong), missing_report=missing_report,
                missing_signal=missing_signal, trials=rows, power=power, segments=segments)


def score(base):
    # Check both batches against independent public pins before opening any original confirmation.
    verify_identity(base)
    for _, _, folder, plan in schedules(base):
        verify_phase(folder, "original", plan)
        ref = plan.public/"probe/receipt.json"
        require((folder/"probe/receipt.json").read_bytes() == ref.read_bytes()
                and probe_seal(folder, plan) == load(ref), "probe differs from independent seal")
    batches = {}
    for batch in BATCHES:
        batch_dir = base/batch
        matched = {p: verify_matched_waveforms(batch_dir, p) for p in ("original", "probe")}
        for name in (LOG, TRACE, "instructions.json"):
            require(len({digest(batch_dir/arm/"probe"/name) for arm in ARMS}) == 1, "unmatched probe instructions or timing")
        arms = {}
        for name, arm, folder, plan in schedules(base):
            if name != batch:
                continue
            run = open_arm(folder, plan)
            save(folder/"results.json", run)
            arms[arm] = {k: run[k] for k in ("verdict","original_states","comparable","opposite_trials",
                                               "matching_deliveries","missing_report","missing_signal")}
        flags_match = [arms[a]["verdict"] for a in ARMS] == ["not_unilateral","unilateral_left","unilateral_right"]
        wrongs = [(n,a) for a in ARMS for n in arms[a]["opposite_trials"]]
        only_flagged = bool(wrongs) and all(arms[a]["verdict"].startswith("unilateral_") for _,a in wrongs)
        batches[batch] = dict(arms=arms, matched_blocks=matched, flags_as_predicted=flags_match,
                              opposites_only_in_flagged_arms=only_flagged,
                              opposite_locations=[dict(number=n, arm=a, verdict=arms[a]["verdict"])
                                                  for n,a in sorted(wrongs)])
    save(base/"score.json", dict(origin="synthetic", batches=batches))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("original", "probe", "score", "compare"))
    parser.add_argument("base", type=Path)
    args = parser.parse_args()
    base = args.base.resolve()
    require(base.is_relative_to(ROOT/"build") and base != ROOT/"build", "choose a dedicated build directory")
    if args.stage == "score":
        score(base)
        return
    for _, _, folder, plan in schedules(base):
        if args.stage == "original":
            original(folder, plan)
        elif args.stage == "probe":
            probe(folder, plan)
        else:
            compare_run(folder, plan.public/"results.json")
    if args.stage == "original":
        verify_identity(base)
    if args.stage == "compare":
        require((base/"score.json").read_bytes() == (PUBLIC/"score.json").read_bytes(),
                "probe score differs from published results")


if __name__ == "__main__":
    main()
