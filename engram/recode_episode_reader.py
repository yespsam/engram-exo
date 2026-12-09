"""Reconstruct a matched 64-episode handoff solely from two verified ASB0 directories."""
import argparse
import json
from pathlib import Path

from engram.downstream import consume
from engram.episode_reader import FIELDS, OBJECTS
from engram.recode_policy import audit_selection, semantic
from engram.retest_policy import final_label, selection

N = 64
IDS = tuple(f"e{i:02d}-q{q}" for i in range(N) for q in range(len(FIELDS)))
BATCHES = ("initial", "replication")
CONDITIONS = ("baseline", "bias")
ARMS = ("A", "C")


def allocated(statuses, batch, arm):
    seed = f"mem64-{batch}"
    if arm == "A":
        return selection(statuses, N, seed, prioritize=True)
    if arm == "C":
        return audit_selection(statuses, N, N // 2, seed)[1]
    raise ValueError("unknown retest arm")


def index_bank(bank):
    if any(bank["other_source_packets"].values()):
        raise ValueError("unexpected companion source")
    table = {}
    sessions = set()
    for event in bank["events"]:
        trial = event["trial_id"]
        if (trial not in IDS or trial in table or event["source"] != "synthetic_fixture"
                or event["subject_id"] != "synthetic" or event.get("action") not in (None, "left", "right")):
            raise ValueError("unexpected synthetic episode field")
        sessions.add(event["session_id"])
        table[trial] = event
    if len(sessions) != 1:
        raise ValueError("missing or mixed session")
    return sessions.pop(), table


def recall(first_bank, retest_bank):
    session, first = index_bank(first_bank)
    second_session, second = index_bank(retest_bank)
    valid = {f"mem64-{batch}-{cond}": batch for batch in BATCHES for cond in CONDITIONS}
    arm = second_session.rsplit("-", 1)[-1]
    if session not in valid or arm not in ARMS or second_session != f"{session}-{arm}" or set(first) != set(IDS):
        raise ValueError("unexpected or mismatched archive sessions")
    indices = allocated([first[t]["delivery_status"] for t in IDS], valid[session], arm)
    if set(second) != {IDS[i] for i in indices}:
        raise ValueError("retest fields differ from the announced allocation")
    answers = []
    for start in range(0, len(IDS), len(FIELDS)):
        answer = {}
        for field, trial in zip(FIELDS, IDS[start:start + len(FIELDS)]):
            label = semantic(second.get(trial, {}).get("action"), arm == "C")
            final = final_label(first[trial].get("action"), label)
            answer[field] = OBJECTS.get(final) if field == "object" else final
        answers.append(answer)
    return dict(id=second_session, answers=answers, first_archive_sha256=first_bank["archive_sha256"],
                second_archive_sha256=retest_bank["archive_sha256"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("first", type=Path)
    cli.add_argument("retest", type=Path)
    args = cli.parse_args()
    print(json.dumps(recall(consume(args.first), consume(args.retest)), separators=(",", ":")))
