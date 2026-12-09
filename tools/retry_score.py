"""Score a sealed software resend experiment against separate simulated sender intentions."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from uuid import UUID

from engram.cartridge import atomic_write


def load_sealed(directory, receipt):
    names = ("decisions.jsonl", "references.json")
    raw = {name: (directory / name).read_bytes() for name in names}
    pins = json.loads(receipt.read_bytes())
    if {name: hashlib.sha256(data).hexdigest() for name, data in raw.items()} != pins:
        raise ValueError("decision or reference digest differs from independent receipt")
    rows = {}
    for line in raw[names[0]].splitlines():
        row = json.loads(line)
        trial = row.pop("id")
        if trial in rows:
            raise ValueError("duplicate decision ID")
        rows[trial] = row
    return rows, json.loads(raw[names[1]])


def check_decision(d):
    first, last = d["readings"]["first"], d["readings"]["last"]
    if first not in (None, "left", "right") or last not in (None, "left", "right") or (first is None) != (last is None):
        raise ValueError("invalid or partial half-reading")
    status = "unknown" if first is None else ("delivered" if first == last else "retry")
    if (d["status"], d["action"]) != (status, first if status == "delivered" else None):
        raise ValueError("action or status disagrees with half-readings")


def check_attempts(row):
    first, second = row["first"], row.get("second")
    check_decision(first)
    if (second is not None) != (first["status"] == "retry"):
        raise ValueError("resend coverage differs from first requests")
    if second is not None:
        check_decision(second)
        if second["signal_sha256"] == first["signal_sha256"] or row["replayed_new_actions"] != 0:
            raise ValueError("missing fresh signal or duplicate action")
    if row["action"] != (second or first)["action"]:
        raise ValueError("persisted action differs from final decision")


def score_pilot(rows, reference):
    trial = str(UUID(int=58))
    if set(reference) != {trial} or reference[trial] not in ("left", "right"):
        raise ValueError("wrong pilot reference")
    statuses = {"clear": "delivered", "conflict": "retry", "missing": "unknown"}
    if set(rows) != set(statuses):
        raise ValueError("incomplete pilot")
    for mode, row in rows.items():
        check_attempts(row)
        if (row["session_id"] != str(UUID(int=941)) or row["trial_id"] != trial
                or row["first"]["readings"] != {"first": "left", "last": "right"}
                or row["second"]["status"] != statuses[mode]
                or row["action"] != (reference[trial] if mode == "clear" else None)):
            raise ValueError(f"pilot failed: {mode}")
    return {mode: dict(status=r["second"]["status"], action=r["action"],
                       replayed_new_actions=r["replayed_new_actions"]) for mode, r in rows.items()}


def outcome(action, intention):
    if action is None:
        return "undelivered"
    return "correct" if action == intention else "wrong"


def score_batch(rows, reference):
    n = len(rows)
    if (set(rows) != {f"b{i:03d}" for i in range(200)} or rows.keys() != reference.keys()
            or Counter(reference.values()) != {"left": 100, "right": 100}):
        raise ValueError("incomplete or unbalanced independent batch")
    first, final, retries = (dict(correct=0, wrong=0, undelivered=0) for _ in range(3))
    terminal = Counter()
    for trial, row in rows.items():
        check_attempts(row)
        first[outcome(row["first"]["action"], reference[trial])] += 1
        result = outcome(row["action"], reference[trial])
        final[result] += 1
        if "second" in row:
            retries[result] += 1
            terminal[row["second"]["status"]] += 1
    extra = sum(retries.values())
    return dict(originals=n, first=first, final=final, among_retries=retries, retry_status=dict(terminal),
                total_sends=n+extra, extra_sends=extra, first_sends_per_100=100,
                final_sends_per_100=(n+extra)*100/n,
                first_per_100={k: v*100/n for k, v in first.items()},
                final_per_100={k: v*100/n for k, v in final.items()})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("stage", choices=("pilot", "batch"))
    cli.add_argument("directory", type=Path)
    cli.add_argument("receipt", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    rows, reference = load_sealed(args.directory, args.receipt)
    score = (score_pilot if args.stage == "pilot" else score_batch)(rows, reference)
    atomic_write(args.output, (json.dumps(score, indent=2) + "\n").encode())
