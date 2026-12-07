"""Score a matched memory-sending session from sealed predictions and a separate key."""
import argparse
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
    sent, trials = indexed(predictions["trials"]), indexed(key["trials"])
    if set(sent) != set(trials):
        raise ValueError("Export every planned attempt, with null for an unavailable output")
    triples, absent = [], Counter()
    for idx, row in trials.items():
        actual, report, decoded = row["studied"], row["report"], sent[idx]["decoded"]
        if actual not in ("left", "right") or any(x not in ("left", "right", None) for x in (report, decoded)):
            raise ValueError("Unknown direction")
        if report is None or decoded is None:
            reason = "both" if report is None and decoded is None else ("report" if report is None else "decoded")
            absent[reason] += 1
            continue
        end, button, feedback = row["send_end_ms"], row["report_ms"], row["feedback_ms"]
        if not all(isinstance(t, (int, float)) and math.isfinite(t) for t in (end, button)):
            raise ValueError("Missing send or report time")
        if end >= button or (feedback is not None and (not math.isfinite(feedback) or feedback <= button)):
            raise ValueError("The report must follow sending and precede any feedback")
        triples.append((actual, report, decoded))
    table = error_counts(triples)
    return dict(attempts=len(trials), complete=len(triples), missing=dict(absent),
                correct_recall_delivered=table[0][0], correct_recall_misdelivered=table[0][1],
                wrong_recall_delivered=table[1][0], wrong_recall_changed_to_studied=table[1][1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    parser.add_argument("key", type=Path)
    args = parser.parse_args()
    print(json.dumps(grade(json.loads(args.predictions.read_bytes()), json.loads(args.key.read_bytes())), indent=2))
