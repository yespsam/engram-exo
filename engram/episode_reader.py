"""Recover three binary fields per synthetic episode from two verified cold archives."""
import argparse
import json
from pathlib import Path

from .downstream import consume
from .retest_policy import final_label, selection

EPISODES = 32
FIELDS = ("object", "first", "last")
OBJECTS = {"left": "cup", "right": "ball"}
IDS = tuple(f"e{i:02d}-q{q}" for i in range(EPISODES) for q in range(len(FIELDS)))
RANK_SEED = "episode-budget"


def index_events(events):
    indexed = {}
    sessions = set()
    for event in events:
        trial = event["trial_id"]
        if (trial not in IDS or trial in indexed or event["source"] != "synthetic_fixture"
                or event["subject_id"] != "synthetic" or event.get("action") not in (None, "left", "right")):
            raise ValueError("unexpected or duplicate episode field")
        sessions.add(event["session_id"])
        indexed[trial] = event
    if len(sessions) != 1 or not sessions <= {"handoff-baseline", "handoff-bias"}:
        raise ValueError("unexpected handoff session")
    return sessions.pop(), indexed


def recall(first_events, second_events):
    session, first = index_events(first_events)
    retry_session, second = index_events(second_events)
    if session != retry_session or set(first) != set(IDS):
        raise ValueError("first archive incomplete or session mismatch")
    selected = selection([first[t]["delivery_status"] for t in IDS], EPISODES, RANK_SEED, prioritize=True)
    if set(second) != {IDS[i] for i in selected}:
        raise ValueError("second archive differs from allocated fields")
    answers = []
    for i in range(EPISODES):
        answer = {}
        for q, field in enumerate(FIELDS):
            trial = IDS[3*i + q]
            label = final_label(first[trial].get("action"), second.get(trial, {}).get("action"))
            answer[field] = OBJECTS.get(label) if field == "object" else label
        answers.append(answer)
    return dict(id=session, answers=answers)


def read(first_dir, second_dir):
    first, second = consume(first_dir), consume(second_dir)
    if any(first["other_source_packets"].values()) or any(second["other_source_packets"].values()):
        raise ValueError("unexpected companion sources")
    return dict(recall(first["events"], second["events"]),
                first_archive_sha256=first["archive_sha256"], second_archive_sha256=second["archive_sha256"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first", type=Path)
    cli.add_argument("second", type=Path)
    args = cli.parse_args()
    print(json.dumps(read(args.first, args.second), separators=(",", ":")))
