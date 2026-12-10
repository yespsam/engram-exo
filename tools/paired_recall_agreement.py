"""Apply the default paired receiver to the exact capture sealed on the second study day."""
import argparse
import json
from pathlib import Path

from engram.cartridge import atomic_write
from engram.paired_packets import MODELS
from tools.active_send import save
from tools.paired_memory_score import check_packets
from tools.paired_packet_demo import CELLS, digest
from tools.paired_recall_inputs import capture_digests, load
from tools.paired_recall_page import ROOT
from tools.simulated_nor_bench import OFF_NS, module, require, succeeded
from tools.simulated_paired_recall import channels, compare_run, power_cycle

RETEST = ROOT/"docs/paired-recall-retest"
RETEST_SEAL = "576aa824106fcf559f4f47c20ea228caed0d9e09f17d459488e2df78cb4d6f93"
PUBLIC = ROOT/"docs/paired-recall-agreement"
STAMP = "2000-01-05T09:01:00Z"
STUDY = "private/study.json"
MANIFEST = "receiver/manifest.json"
WAVE = "blind/waveform.exo"
PRED = "blind/predictions.json"
PACKETS = "blind/packets.asend.jsonl"
TARGET = 10


def source_receipt(source):
    pin = RETEST/"receipt.json"
    require(digest(pin) == RETEST_SEAL, "wrong source seal")
    original = load(pin)
    for name in (STUDY, MANIFEST, WAVE):
        require(digest(source/name) == original["files"][name], f"{name} differs from original")
    require(capture_digests(source/"receiver/capture.npz") == original["capture_arrays"],
            "capture arrays differ from the retest seal")
    identity = original["studies"]["retest"]
    require(load(source/STUDY)["study_id"] == identity["study_id"]
            and identity["study_sha256"] == original["files"][STUDY]
            and load(source/MANIFEST)["session"] == identity["session"] == original["session"],
            "wrong study or capture session")
    return original


def snapshot(source_seal, base):
    return dict(origin="synthetic", retest_receipt_sha256=RETEST_SEAL, study=source_seal["studies"]["retest"],
                manifest_sha256=source_seal["files"][MANIFEST],
                files={name: digest(base/name) for name in (PRED, PACKETS, WAVE)})


def prepare(source, base):
    original = source_receipt(source)
    # No previous predictions or answer key are inputs to this process.
    result = succeeded(module("source_memory.paired_send", source/MANIFEST, base/PRED,
                              "--capture", source/"receiver/capture.npz", "--packets", base/PACKETS,
                              "--subject-id", "synthetic", "--timestamp-utc", STAMP))
    atomic_write(base/WAVE, (source/WAVE).read_bytes())
    seal = snapshot(original, base)
    require(seal["files"][PRED] == result.stdout.decode().strip() and
            seal["files"][WAVE] == original["files"][WAVE], "blind export digest mismatch")
    save(base/"receipt.json", seal)


def open_gate(source, base):
    original = source_receipt(source)
    seal = snapshot(original, base)
    ref = PUBLIC/"receipt.json"
    require((base/"receipt.json").read_bytes() == ref.read_bytes() and seal == load(ref),
            "agreement files differ from the published blind seal")
    pred = load(base/PRED)
    packets = check_packets(pred, (base/PACKETS).read_bytes())
    ids = [r["trial"] for r in load(source/MANIFEST)["trials"][48:]]
    require(len(ids) == 12 and pred["session"] == original["session"] and pred["origin"] == "synthetic"
            and [r["trial"] for r in pred["trials"]] == ids and [p["trial_id"] for p in packets] == ids
            and all(p["model_version"] == MODELS["agreement"] and p["timestamp_utc"] == STAMP
                    and p["source"] == "synthetic_fixture" for p in packets), "wrong blind packet roster")
    row, packet = pred["trials"][TARGET-1], packets[TARGET-1]
    return dict(test=TARGET, trial_id=row["trial"], readings=row["readings"],
                delivery_status=packet["delivery_status"], intent_label=packet["intent_label"],
                resend_requested=packet["delivery_status"] == "retry")


def score_untriggered(source, base):
    # This closure is only for a sealed session whose trial 10 did not request another send.
    gate = open_gate(source, base)
    require(not gate["resend_requested"], "a new, separately sealed transmission is required before closure")
    original = load(RETEST/"receipt.json")
    pred = load(base/PRED)
    require(channels(pred) == original["lane_sha256"], "ten-flash or control lane differs from retest")
    key = source/"private/key.json"
    seal = load(PUBLIC/"receipt.json")
    args = [base/PRED, key, "--prediction-sha256", seal["files"][PRED],
            "--key-sha256", original["files"]["private/key.json"]]
    ten = json.loads(succeeded(module("tools.paired_memory_score", *args)).stdout)
    historical = RETEST/"results.json"
    require(digest(historical) == "15f463be04c390d4b5e00bdfb7f13cbee53cdb16ca24e724298fb65e95d70360",
            "published ten-flash report differs")
    previous = load(historical)["score"]
    fields = ("attempts", "complete", "missing", *CELLS)
    ten_counts = {k: ten[k] for k in fields}
    require(ten_counts == {k: previous[k] for k in fields}, "ten-flash outcomes differ from published results")

    power = power_cycle(base, STAMP)
    require(power["off_ns"] >= OFF_NS and power["packets_sha256"] == seal["files"][PACKETS]
            and power["waveform_sha256"] == original["files"][WAVE], "cold archive differs from seals")
    agreement = json.loads(succeeded(module("tools.paired_memory_score", *args,
                           "--packets", base/"cold-packets.asend.jsonl",
                           "--packets-sha256", seal["files"][PACKETS])).stdout)
    states = {s: agreement["packet_status"].get(s, 0) for s in ("delivered", "retry", "unknown")}
    require(sum(states.values()) == power["packet_count"] == len(pred["trials"]), "wrong cold packet count")
    by_id = {r["trial"]: r for r in load(key)["trials"]}
    report = by_id[gate["trial_id"]]["report"]
    matches = gate["intent_label"] == report if gate["delivery_status"] == "delivered" and report else None
    save(base/"results.json", dict(origin="synthetic", receipt_sha256=digest(PUBLIC/"receipt.json"),
         original_ten=ten_counts, agreement=dict(model_version=agreement["model_version"], packet_status=states,
         target=gate, target_report=report, target_matches_report=matches),
         expected_retry_observed=gate["resend_requested"],
         resend=dict(status="not_triggered", attempts=0, packet=None, delivery_after_resend=None),
         power=power))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("prepare", "gate", "score", "compare"))
    cli.add_argument("source", type=Path, help="existing sealed paired-recall-retest build")
    cli.add_argument("output", type=Path, help="separate directory for this policy")
    args = cli.parse_args()
    source, base = args.source.resolve(), args.output.resolve()
    docs = ROOT/"docs"
    require(source != base and source not in base.parents and base not in source.parents
            and base != docs and docs not in base.parents and base not in docs.parents,
            "choose a separate output directory")
    if args.stage == "prepare":
        prepare(source, base)
    elif args.stage == "gate":
        print(json.dumps(open_gate(source, base), indent=2))
    elif args.stage == "score":
        score_untriggered(source, base)
    else:
        compare_run(base, PUBLIC/"results.json")


if __name__ == "__main__":
    main()
