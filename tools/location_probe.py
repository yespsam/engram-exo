"""Score one completed desktop self-location session without assigning an identity label."""
import argparse
import json
import math
from pathlib import Path


SCHEMA = "exo-location-probe/1"
RECALL = {"simultaneous", "sequential", "A", "B", "other", "unsure"}
GAP = 500
HOLD = 20_000
WINDOW = 5_000
MIN_DELAY = 5_000
MAX_DELAY = 13_000


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Expected a nonnegative finite time")
    return value


def count_probe(view, start, end, probe):
    delay = probe["delay_ms"]
    shown, closed = number(probe["shown_ms"]), number(probe["closed_ms"])
    if (type(delay) is not int or not MIN_DELAY <= delay <= MAX_DELAY
            or not delay <= shown-start <= delay+GAP or not shown <= closed <= end):
        raise ValueError("Probe timing outside the planned view")
    answer = probe["answer"]
    if answer is None:
        if probe["answer_ms"] is not None or not WINDOW <= closed-shown <= WINDOW+GAP:
            raise ValueError("A missed prompt must have expired")
        return "missed"
    if (answer not in ("A", "B", "both", "other", "unsure") or number(probe["answer_ms"]) != closed
            or closed-shown >= WINDOW):
        raise ValueError("Invalid or late response")
    if answer in ("A", "B"):
        return "current_view" if answer == view else "other_view"
    return answer


def score_block(block, views, previous_recall):
    counts = {v: dict.fromkeys(("current_view", "other_view", "both", "other", "unsure", "missed"), 0)
              for v in ("A", "B")}
    observations = []
    phases = block["phases"]
    if len(phases) != 8 or [p["view"] for p in phases] != views:
        raise ValueError("Expected eight alternating, matched views")
    last_end = None
    for index, phase in enumerate(phases, 1):
        start, end = number(phase["start_ms"]), number(phase["end_ms"])
        if ((last_end is not None and start != last_end) or start < previous_recall
                or not HOLD <= end-start <= HOLD+GAP or number(phase["max_gap_ms"]) > GAP):
            raise ValueError("Discontinuous or invalid view timing")
        last_end = end
        probe, view = phase["probe"], phase["view"]
        if probe is not None:
            category = count_probe(view, start, end, probe)
            counts[view][category] += 1
            answered = probe["answer_ms"]
            observations.append(dict(phase=index, view=view, report=probe["answer"],
                                     ms_since_view=probe["shown_ms"]-start,
                                     response_ms=None if answered is None else answered-probe["shown_ms"]))
    expected = 3 if block["probed"] else 0
    if any(sum(row.values()) != expected for row in counts.values()):
        raise ValueError("Expected the planned number of probes per view")
    if block["recall"] not in RECALL or number(block["recall_ms"]) < last_end:
        raise ValueError("Missing or premature whole-block report")
    return dict(probes=2*expected, by_view=counts, observations=observations,
                max_frame_gap_ms=max(p["max_gap_ms"] for p in phases), recall=block["recall"])


def score(log):
    if (log["schema"] != SCHEMA or log["source"] not in ("desktop", "browser_test", "synthetic")
            or not isinstance(log["session"], str) or not log["session"]):
        raise ValueError("Unrecognized session metadata")
    result = {k: log[k] for k in ("session", "source", "status")}
    if log["status"] == "interrupted":
        return dict(result, reason=log["reason"])
    if log["status"] != "complete" or log["reason"] is not None:
        raise ValueError("Only completed sessions may be scored")
    blocks = log["blocks"]
    if (len(blocks) != 2 or any(type(b["probed"]) is not bool for b in blocks)
            or sum(b["probed"] for b in blocks) != 1):
        raise ValueError("Expected one sampled and one probe-free block")
    views = [p["view"] for p in blocks[0]["phases"]]
    if views not in (["A","B"]*4, ["B","A"]*4):
        raise ValueError("Invalid view sequence")
    previous_recall = 0
    result["order"] = []
    for block in blocks:
        name = "sampled" if block["probed"] else "probe_free"
        result["order"].append(name)
        result[name] = score_block(block, views, previous_recall)
        previous_recall = block["recall_ms"]
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(score(json.loads(args.record.read_bytes())), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
