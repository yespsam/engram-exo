"""Score a matched memory-sending session from sealed predictions and a separate key."""
import argparse
import hashlib
from collections import Counter
import json
import math
from pathlib import Path
from statistics import NormalDist

from engram.active_packet import decode_sidecar
from engram.cartridge import atomic_write
from engram.paired_packets import MODELS, paired_sidecar


def error_counts(triples):
    table = [[0, 0], [0, 0]]
    for studied, reported, decoded in triples:
        table[int(studied != reported)][int(decoded != reported)] += 1
    return table


def indexed(rows):
    ids = [r["trial"] for r in rows]
    if not ids or any(not isinstance(x, str) or not x for x in ids) or len(ids) != len(set(ids)):
        raise ValueError("Expected distinct, non-empty trial IDs")
    return dict(zip(ids, rows))


def delivery_diagnostics(triples):
    """Summarize agreement on complete pairs, conditional on the person's reported side."""
    counts = Counter((report, decoded) for _, report, decoded in triples)
    n = len(triples)
    hits = counts["right", "right"] + counts["left", "left"]
    by_side = {side: dict(hits=counts[side, side], scored=sum(counts[side, d] for d in ("left", "right")))
               for side in ("left", "right")}
    result = dict(by_reported_side=by_side, balanced_accuracy=None, agreement_wilson95=None,
                  fixed_margins_p_greater=None)
    if not n:
        return result
    if all(row["scored"] for row in by_side.values()):
        result["balanced_accuracy"] = sum(row["hits"] / row["scored"] for row in by_side.values()) / 2
    fraction = hits / n
    z = NormalDist().inv_cdf(0.975)
    denominator = 1 + z**2 / n
    center = (fraction + z**2 / (2*n)) / denominator
    radius = z * math.sqrt(fraction*(1-fraction)/n + z**2/(4*n*n)) / denominator
    result["agreement_wilson95"] = [0.0 if not hits else center-radius, 1.0 if hits == n else center+radius]
    # Under shuffling, the overlap of the two sets of "right" answers is hypergeometric.
    reported = by_side["right"]["scored"]
    predicted = counts["left", "right"] + counts["right", "right"]
    tail = sum(math.comb(reported, both) * math.comb(n-reported, predicted-both)
               for both in range(counts["right", "right"], min(reported, predicted)+1))
    result["fixed_margins_p_greater"] = tail / math.comb(n, predicted)
    return result


def paired_controls(sent, trials):
    totals = {name: dict(scored=0, hits=0, eeg_only_correct=0, control_only_correct=0)
              for name in ("eye", "pre")}
    for idx, row in sent.items():
        outputs = row.get("controls")
        if not isinstance(outputs, dict) or set(outputs) != set(totals):
            raise ValueError("Expected both controls for every planned trial")
        report, decoded = trials[idx]["report"], row["decoded"]
        for name, direction in outputs.items():
            if direction not in (None, "left", "right") or (decoded is None) != (direction is None):
                raise ValueError("Controls and primary EEG must cover the same trials")
            if report is None or decoded is None:
                continue
            eeg_hit, control_hit = decoded == report, direction == report
            score = totals[name]
            score["scored"] += 1
            score["hits"] += int(control_hit)
            score["eeg_only_correct"] += int(eeg_hit and not control_hit)
            score["control_only_correct"] += int(control_hit and not eeg_hit)
    return totals


def grade(predictions, key):
    if not key["session"] or key["session"] != predictions["session"]:
        raise ValueError("Session IDs must match")
    versioned = "protocol" in key or "protocol" in predictions
    if versioned:
        if (key.get("protocol") != "exo-paired-send/1" or predictions.get("protocol") != key["protocol"]
                or key.get("origin") not in ("synthetic", "behavior_only", "recorded")
                or predictions.get("origin") != key["origin"] or key.get("status") != "complete"
                or predictions.get("status") != "complete"):
            raise ValueError("Protocol, origin or completed status disagree")
    sent, trials = indexed(predictions["trials"]), indexed(key["trials"])
    if set(sent) != set(trials):
        raise ValueError("Export every planned attempt, with null for an unavailable output")
    if versioned and len(trials) != 12:
        raise ValueError("Expected all 12 planned memory trials")
    triples, absent = [], Counter()
    for idx, row in trials.items():
        actual, report, decoded = row["studied"], row["report"], sent[idx]["decoded"]
        if actual not in ("left", "right") or any(x not in ("left", "right", None) for x in (report, decoded)):
            raise ValueError("Unknown direction")
        if versioned or (report is not None and decoded is not None):
            end, button, feedback = row["send_end_ms"], row["report_ms"], row["feedback_ms"]
            times = (end, button) if feedback is None else (end, button, feedback)
            if not all(type(t) in (float, int) and math.isfinite(t) for t in times):
                raise ValueError("Missing or invalid send, report or feedback time")
            if end >= button or (feedback is not None and feedback <= button):
                raise ValueError("The report must follow sending and precede any feedback")
        if versioned and key["origin"] == "behavior_only" and decoded is not None:
            raise ValueError("Behavioral rehearsals have no decoded EEG answer")
        if report is None or decoded is None:
            reason = "both" if report is None and decoded is None else ("report" if report is None else "decoded")
            absent[reason] += 1
            continue
        triples.append((actual, report, decoded))
    table = error_counts(triples)
    result = dict(attempts=len(trials), complete=len(triples), missing=dict(absent),
                correct_recall_delivered=table[0][0], correct_recall_misdelivered=table[0][1],
                wrong_recall_delivered=table[1][0], wrong_recall_changed_to_studied=table[1][1])
    if versioned:
        result.update(origin=key["origin"], session=key["session"])
        reported = [r for r in trials.values() if r["report"] is not None]
        result["study_to_report"] = dict(
            hits=sum(r["studied"] == r["report"] for r in reported), scored=len(reported))
        result["report_to_receiver"] = dict(hits=table[0][0] + table[1][0], scored=len(triples))
        result["delivery_diagnostics"] = delivery_diagnostics(triples)
        if any("controls" in row for row in sent.values()):
            result["paired_controls"] = paired_controls(sent, trials)
        if "studied_at" in key or "started_at" in key or key["origin"] != "synthetic":
            finish, start = key.get("studied_at"), key.get("started_at")
            if type(finish) is not int or type(start) is not int or finish <= 0 or start < finish:
                raise ValueError("Missing or inconsistent study and recall times")
            result["retention_hours"] = (start - finish) / 3_600_000
    return result


def check_packets(predictions, blob):
    packets = decode_sidecar(blob)
    header = packets[0]
    policy = next((k for k, v in MODELS.items() if v == header["model_version"]), None)
    expected = paired_sidecar(predictions, header["subject_id"], header["timestamp_utc"], policy)
    if blob != expected:
        raise ValueError("packets differ from the sealed blind decisions")
    return packets


def grade_packets(predictions, key, packets):
    # Only deliveries carry a direction. Keep the cause of a non-delivery separately.
    trials = []
    for packet in packets:
        delivered = packet["delivery_status"] == "delivered"
        row = dict(trial=packet["trial_id"], decoded=packet["intent_label"] if delivered else None)
        if "controls" in packet:
            # Compare ten-flash controls on the same delivered trials as this receiver.
            row["controls"] = {name: packet["controls"][source] if delivered else None for name, source in
                               (("eye", "eog_control"), ("pre", "prestim_control"))}
        trials.append(row)
    result = grade(dict(predictions, trials=trials), key)
    result["packet_status"] = dict(Counter(p["delivery_status"] for p in packets))
    result["model_version"] = packets[0]["model_version"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("key", type=Path)
    parser.add_argument("--prediction-sha256", help="digest recorded before opening the key")
    parser.add_argument("--key-sha256", help="independently sealed scoring key digest")
    parser.add_argument("--packets", type=Path, help="grade the independently restored ASEND ledger")
    parser.add_argument("--packets-sha256", help="packet digest sealed before scoring")
    parser.add_argument("--export-packets", type=Path, help="export verified blind packets alongside scoring")
    parser.add_argument("--results", type=Path, help="write the verified score to this file")
    args = parser.parse_args()
    if args.results and args.results.resolve() in {p.resolve() for p in
            (args.predictions, args.key, args.packets, args.export_packets) if p}:
        parser.error("choose a separate results path")
    if args.packets and not (args.prediction_sha256 and args.packets_sha256):
        parser.error("packet scoring requires both independently recorded digests")
    if not args.packets and (args.packets_sha256 or args.export_packets):
        parser.error("packet options require --packets")
    if args.export_packets and args.export_packets.resolve() in {p.resolve() for p in
                                                                (args.key, args.predictions, args.packets)}:
        parser.error("choose a separate packet export path")
    raw = args.predictions.read_bytes()
    if args.prediction_sha256 and hashlib.sha256(raw).hexdigest() != args.prediction_sha256:
        parser.error("Prediction file differs from the recorded digest")
    predictions = json.loads(raw)
    if args.packets:
        blob = args.packets.read_bytes()
        if hashlib.sha256(blob).hexdigest() != args.packets_sha256:
            parser.error("packet file differs from the recorded digest")
        packets = check_packets(predictions, blob)
    key_bytes = args.key.read_bytes()
    if args.key_sha256 is not None and hashlib.sha256(key_bytes).hexdigest() != args.key_sha256:
        parser.error("Scoring key differs from the recorded digest")
    if args.packets:
        score = grade_packets(predictions, json.loads(key_bytes), packets)
        if args.export_packets:
            atomic_write(args.export_packets, blob)
    else:
        score = grade(predictions, json.loads(key_bytes))
    output = json.dumps(score, indent=2)
    if args.results:
        atomic_write(args.results, (output+"\n").encode("utf-8"))
    else:
        print(output)
