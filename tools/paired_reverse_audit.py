"""Seal, select, transmit and independently grade the reverse-code checks on a new recall day."""
import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

import numpy as np

from engram.active_packet import decode_sidecar
from engram.cartridge import atomic_write, decode, encode
from engram.packet_bank import read_archive
from engram.paired_packets import paired_sidecar
from tools.active_send import save
from tools.paired_packet_demo import CELLS, digest
from tools.paired_recall_inputs import capture_digests, load
from tools.paired_recall_page import INTERVAL_MS, ROOT
from tools.reverse_audit_capture import (BUDGET, INITIAL, PERIOD, REPLICATION,
                                         REVERSE, calibration_and_checks, collect_checks, collect_original, intention)
from tools.simulated_nor_bench import OFF_NS, module, require, succeeded
from tools.simulated_paired_recall import compare_run, power_cycle

LOG, CAP = "receiver/manifest.json", "receiver/capture.npz"
WAVE, PKT, PRED = "blind/waveform.exo", "blind/packets.asend.jsonl", "blind/predictions.json"
KEY, STUDY, TRACE = "private/key.json", "private/study.json", "private/page-trace.json"


def phase_seal(base, phase, plan):
    folder = base/phase
    files = [LOG, WAVE, PKT, PRED, KEY, TRACE]
    arrays = {CAP: capture_digests(folder/CAP)}
    parent = {}
    if phase == "original":
        files += [STUDY, "private/prompts.json"]
        if plan == REPLICATION:
            parent = dict(study_id=load(folder/STUDY)["study_id"], study_day=plan.study_day.isoformat())
    else:
        files += ["receiver/decode-manifest.json", "links.json", "blind/physical.json", "decisions.json"]
        arrays["receiver/decode-capture.npz"] = capture_digests(folder/"receiver/decode-capture.npz")
        parent = dict(original_receipt_sha256=digest(plan.public/"original/receipt.json"),
                      selection_sha256=digest(plan.public/"selection.json"))
    return dict(origin="synthetic", session=load(folder/LOG)["session"],
                files={f: digest(folder/f) for f in files}, capture_arrays=arrays, **parent)


def verify_phase(base, phase, plan):
    ref = plan.public/phase/"receipt.json"
    require((base/phase/"receipt.json").read_bytes() == ref.read_bytes() and phase_seal(base, phase, plan) == load(ref),
            f"{phase} inputs differ from the independent seal")


def original(base, plan):
    folder = base/"original"
    if (folder/STUDY).exists():
        require(load(folder/STUDY)["completed_at"] == plan.epoch+24_000, "choose a separate study directory")
    collect_original(folder, plan)
    study = load(folder/STUDY)
    require(study["study_id"] != "a0bb28e5-d3e5-42f0-8bef-61c76718875e" and
            digest(folder/STUDY) != "71be30754c5b503ea15539e837daec62fbd02863d5852666bac7b800a6cc8019",
            "old study reused")
    if plan == REPLICATION:
        ref = INITIAL.public/"original/receipt.json"
        require(digest(ref) == "61495edb3aaa73ca67af8bc931cac4495741dd8d567f4962e725caa987624502",
                "wrong previous original seal")
        previous = load(ref)
        require(study["study_id"] != "4074cb8c-0434-481c-9b1c-093ed3e42705"
                and digest(folder/STUDY) != previous["files"][STUDY]
                and load(folder/LOG)["session"] != previous["session"], "replication reused the previous study")
    run = succeeded(module("source_memory.paired_send", folder/LOG, folder/PRED, "--capture", folder/CAP,
                           "--packets", folder/PKT, "--subject-id", "synthetic", "--timestamp-utc", plan.packet_stamp(reverse=False)))
    require(run.stdout.decode().strip() == digest(folder/PRED), "wrong original prediction digest")
    save(folder/"receipt.json", phase_seal(base, "original", plan))


def select(manifest, ledger, ref):
    # The selector takes only the blind schedule, packet ledger and independent pins.
    pins = load(ref)["files"]
    require(digest(manifest) == pins[LOG] and digest(ledger) == pins[PKT], "wrong selector inputs")
    ids = [r["trial"] for r in load(manifest)["trials"][48:]]
    packets = decode_sidecar(ledger.read_bytes())
    require(len(ids) == 12 and ids == [p["trial_id"] for p in packets], "wrong original trial order")
    selected = [dict(number=i, original_trial=p["trial_id"])
                for i, p in enumerate(packets, 1) if p["delivery_status"] == "delivered"][:BUDGET]
    require(len(selected) == BUDGET, "insufficient delivered trials for fixed budget")
    return dict(original_receipt_sha256=digest(ref), budget=BUDGET, selected=selected)


def selection(base, plan):
    return select(base/"original"/LOG, base/"original"/PKT, plan.public/"original/receipt.json")


def locked_selection(base, plan):
    result = selection(base, plan)
    ref = plan.public/"selection.json"
    require((base/"selection.json").read_bytes() == ref.read_bytes() and result == load(ref),
            "selection differs from the independent seal")
    return result["selected"]


def decisions(original_packets, audit_packets, links):
    audits = {p["trial_id"]: p for p in audit_packets}
    require(len(links) == len(audits) == BUDGET and set(audits) == {r["audit_trial"] for r in links}
            and len({r["original_trial"] for r in links}) == BUDGET, "invalid check pairing")
    by_original = {r["original_trial"]: r for r in links}
    require(set(by_original) <= {p["trial_id"] for p in original_packets}, "unknown parent trial")
    rows = []
    for n, pkt in enumerate(original_packets, 1):
        status, label = pkt["delivery_status"], pkt["intent_label"]
        row = dict(number=n, trial=pkt["trial_id"], original_status=status, original_label=label,
                   final_status=status, final_label=label, reason="not_selected")
        if pkt["trial_id"] in by_original:
            link = by_original[pkt["trial_id"]]
            check = audits[link["audit_trial"]]
            require(link["number"] == n and status == "delivered", "ineligible check")
            row.update(audit_trial=check["trial_id"], audit_status=check["delivery_status"],
                       audit_semantic_label=check["intent_label"])
            if check["delivery_status"] == "delivered" and check["intent_label"] == label:
                row["reason"] = "same"
            else:
                why = "opposite" if check["delivery_status"] == "delivered" else check["delivery_status"]
                row.update(final_status="unknown", final_label="unknown", reason=why)
        rows.append(row)
    return rows


def audit(base, plan):
    verify_phase(base, "original", plan)
    selected = locked_selection(base, plan)
    first, folder = base/"original", base/"audit"
    collect_checks(first, folder, selected, plan)
    calibration_and_checks(first, folder)
    succeeded(module("tools.reverse_audit_capture", folder/"receiver/decode-manifest.json",
                     folder/"receiver/decode-capture.npz", folder/"blind", "--timestamp", plan.packet_stamp(reverse=True)))
    rows = decisions(decode_sidecar((first/PKT).read_bytes()), decode_sidecar((folder/PKT).read_bytes()),
                     load(folder/"links.json"))
    save(folder/"decisions.json", rows)
    save(folder/"receipt.json", phase_seal(base, "audit", plan))


def validate_reports(folder, study, origin, phase, plan):
    key, log = load(folder/KEY), load(folder/LOG)
    start = study["completed_at"]+INTERVAL_MS if phase == "original" else plan.audit_epoch
    require(key["origin"] == log["origin"] == "synthetic" and key["status"] == log["status"] == "complete"
            and key["session"] == log["session"] == origin and key["study_id"] == study["study_id"]
            and key["studied_at"] == study["completed_at"] and key["started_at"] == start,
            "key and study chronology disagree")
    offset = 48 if phase == "original" else 0
    require([r["trial"] for r in key["trials"]] == [r["trial"] for r in log["trials"][offset:]], "key roster differs")
    sides = {r["word"]: r["studied"] for r in study["items"]}
    edges = load(folder/TRACE)["edges"]
    for i, row in enumerate(key["trials"], offset):
        require(row["studied"] == sides[row["word"]] and row["send_end_ms"] == edges[22*i+20][0]
                and row["report_ms"] > edges[22*i+21][0] and row["feedback_ms"] is None,
                "wrong position, premature report or feedback")
    return {r["trial"]: r for r in key["trials"]}


def check_physical_pairs(first, audit, links, reports, noise_seed):
    # Measure the common (bias) and sign-changing (intent) components of the two saved recordings.
    logs = load(first/LOG)["trials"][48:]
    with np.load(first/CAP, allow_pickle=False) as orig, np.load(audit/CAP, allow_pickle=False) as rev:
        uv, check = orig["uv"], rev["uv"]
    start_orig, start_check = len(uv)-60*PERIOD, len(check)-BUDGET*PERIOD
    measured = []
    for position, link in enumerate(links):
        n = link["number"]
        index = 48+n-1
        begin = start_orig+index*PERIOD
        other = start_check+position*PERIOD
        a = uv[begin:begin+PERIOD].astype(float)
        b = check[other:other+PERIOD].astype(float)
        noise = np.random.default_rng(noise_seed+index).normal(0, 1, a.shape).astype("float32")
        template = np.zeros_like(a)
        for j, side in enumerate(logs[n-1]["green_left"]):
            at = 100+215*j
            template[at+45:at+75, :8:2] = 2*side-1
            template[at+45:at+75, 1:8:2] = 1-2*side
        bias = 5 if n % 2 == 0 else 0
        intended = intention(reports[link["original_trial"]]["studied"], n)
        require(np.allclose((a+b)/2-noise, bias*template, atol=1e-6, rtol=0) and
                np.allclose((a-b)/2, (2*intended-1)*3*template, atol=1e-6, rtol=0),
                "physical bias, background or reversed intention differs")
        measured.append(dict(number=n, matched_noise_seed=noise_seed+index, physical_right_bias=bias))
    return measured


def archive(base, plan, followup="audit"):
    first, audit = base/"original", base/followup
    a, b = (decode((f/WAVE).read_bytes()) for f in (first, audit))
    require((a.source, a.rate, a.label) == (b.source, b.rate, b.label) and not a.events and not b.events,
            "incompatible P8 segments")
    atomic_write(base/WAVE, encode(replace(a, samples=a.samples+b.samples)))
    orig_bytes, check_bytes = ((f/PKT).read_bytes() for f in (first, audit))
    atomic_write(base/PKT, orig_bytes+check_bytes)
    power = power_cycle(base, plan.packet_stamp(reverse=True), packet_count=12+BUDGET)
    cold_wave, ledger, manifest = read_archive((base/"cold.nor").read_bytes())
    cut = len(a.samples)
    combined = decode(cold_wave)
    require(power["off_ns"] >= OFF_NS and ledger[:len(orig_bytes)] == orig_bytes and
            ledger[len(orig_bytes):] == check_bytes and
            encode(replace(combined, samples=combined.samples[:cut])) == (first/WAVE).read_bytes() and
            encode(replace(combined, samples=combined.samples[cut:])) == (audit/WAVE).read_bytes(),
            "cold archive segment differs from sealed input")
    segments = [dict(first_sample=start, samples=len(w.samples), waveform_sha256=digest(f/WAVE),
                     packets_sha256=digest(f/PKT)) for start,w,f in ((0,a,first),(cut,b,audit))]
    return power, segments, decode_sidecar(ledger)


def grade(base, plan):
    selected = locked_selection(base, plan)
    for phase in ("original", "audit"):
        verify_phase(base, phase, plan)
    first, check = base/"original", base/"audit"
    links = load(check/"links.json")
    require([{k: r[k] for k in ("number", "original_trial")} for r in links] == selected, "links differ from selection")
    study = load(first/STUDY)
    session = load(first/LOG)["session"]
    reports = validate_reports(first, study, session, "original", plan)
    followup = validate_reports(check, study, session, "audit", plan)
    require(all(reports[r["original_trial"]]["word"] == followup[r["audit_trial"]]["word"] for r in links),
            "wrong item in reverse transmission")
    physical_pairs = check_physical_pairs(first, check, links, reports, plan.noise_seed)
    power, segments, packets = archive(base, plan)
    for folder, size, stamp, group in ((first, 12, plan.packet_stamp(reverse=False), packets[:12]),
                                       (check, BUDGET, plan.packet_stamp(reverse=True), packets[12:])):
        require(len(group) == size and (folder/PKT).read_bytes() == paired_sidecar(
            load(folder/PRED), "synthetic", stamp, "agreement", test_count=size), "cold packet and prediction differ")
    rows = decisions(packets[:12], packets[12:], links)
    require(rows == load(check/"decisions.json"), "cold adjudication differs from blind decisions")
    physical = {r["trial"]: r for r in load(check/"blind/physical.json")["trials"]}
    for row in load(check/PRED)["trials"]:
        raw = physical[row["trial"]]
        require(row["decoded"] == REVERSE[raw["decoded"]] and all(
            row[field] == {k: REVERSE[v] for k, v in raw[field].items()} for field in ("readings", "controls")),
            "semantic direction does not match the registered reverse code")
    withdrawn = Counter(opposite=0, same=0, missing_report=0)
    opposite = comparable = 0
    for row in rows:
        report = reports[row["trial"]]["report"]
        row["original_report"] = report
        if row["original_status"] == "delivered" and report is not None:
            comparable += 1
            opposite += int(row["original_label"] != report)
        if "audit_trial" in row:
            new = row["audit_trial"]
            row.update(audit_physical_readings=physical[new]["readings"], audit_report=followup[new]["report"])
            if row["final_status"] == "unknown":
                category = "missing_report" if report is None else ("same" if report == row["original_label"] else "opposite")
                withdrawn[category] += 1
    n = sum(r["original_status"] == "delivered" and r["final_status"] == "unknown" for r in rows)
    require(n == sum(withdrawn.values()), "withdrawals do not reconcile")
    pins = load(plan.public/"original/receipt.json")["files"]
    ten = json.loads(succeeded(module("tools.paired_memory_score", first/PRED, first/KEY,
                           "--prediction-sha256", pins[PRED], "--key-sha256", pins[KEY])).stdout)
    states = Counter(p["delivery_status"] for p in packets[:12])
    save(base/"results.json", dict(origin="synthetic", study_id=study["study_id"], session=session,
         elapsed_ms=INTERVAL_MS, original_seal=digest(plan.public/"original/receipt.json"),
         selection_sha256=digest(plan.public/"selection.json"), audit_seal=digest(plan.public/"audit/receipt.json"),
         original_ten={k:ten[k] for k in ("attempts","complete","missing",*CELLS)},
         original_agreement={k:states[k] for k in ("delivered","retry","unknown")},
         opposite_to_report=dict(count=opposite, comparable=comparable),
         checks=BUDGET, withdrawn=n, withdrawn_by_original_report=dict(withdrawn),
         reasons=dict(Counter(r["reason"] for r in rows if "audit_trial" in r)),
         trials=rows, physical_pairs=physical_pairs, segments=segments, power=power))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("original","select","audit","score","compare"))
    cli.add_argument("base", type=Path)
    cli.add_argument("--replication", action="store_true", help="use the January 10 study and its separate seals")
    args = cli.parse_args()
    plan = REPLICATION if args.replication else INITIAL
    folder = args.base.resolve()
    require(ROOT/"docs" not in folder.parents and folder != ROOT/"docs" and folder not in ROOT.parents and folder != ROOT
            and not (folder/"private/study.json").exists(), "choose a separate bench directory")
    if args.stage == "original":
        original(folder, plan)
    elif args.stage == "select":
        save(folder/"selection.json", selection(folder, plan))
    elif args.stage == "audit":
        audit(folder, plan)
    elif args.stage == "score":
        grade(folder, plan)
    else:
        compare_run(folder, plan.public/"results.json")
