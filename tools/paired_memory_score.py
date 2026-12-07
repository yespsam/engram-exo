"""Score a matched memory-sending session from sealed predictions and a separate key."""
import argparse
import hashlib
from collections import Counter
import json
import math
from pathlib import Path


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
        if "studied_at" in key or "started_at" in key or key["origin"] != "synthetic":
            finish, start = key.get("studied_at"), key.get("started_at")
            if type(finish) is not int or type(start) is not int or finish <= 0 or start < finish:
                raise ValueError("Missing or inconsistent study and recall times")
            result["retention_hours"] = (start - finish) / 3_600_000
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("key", type=Path)
    parser.add_argument("--prediction-sha256", help="digest recorded before opening the key")
    args = parser.parse_args()
    raw = args.predictions.read_bytes()
    if args.prediction_sha256 and hashlib.sha256(raw).hexdigest() != args.prediction_sha256:
        parser.error("Prediction file differs from the recorded digest")
    print(json.dumps(grade(json.loads(raw), json.loads(args.key.read_bytes())), indent=2))
