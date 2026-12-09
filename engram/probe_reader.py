"""Read a matched episode handoff, using only verified archives to select the retest code."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from engram.downstream import consume
from engram.recode_episode_reader import IDS, N, index_bank
from engram.recode_policy import audit_selection, semantic
from engram.retest_policy import final_label, selection

ARMS = ("A", "F", "P")
SINGLE_GAP = "single-gap"
SCHEDULE = "LRRLRLLR"
PROBES = tuple(f"p{i}" for i in range(len(SCHEDULE)))
STATUS = {"L": "delivered", "R": "delivered", "x": "retry", "-": "unknown"}
LABEL = {"L": "left", "R": "right", "x": None, "-": None}
SYMBOL = {"left": "L", "right": "R", None: "?"}


def symbol(event):
    if event["delivery_status"] == "delivered":
        return SYMBOL[event["action"]]
    return {"retry": "x", "unknown": "-"}[event["delivery_status"]]


def detect(reads):
    if len(reads) != len(PROBES) or any(c not in STATUS for c in reads):
        raise ValueError("invalid probe roster or readings")
    right_errors = sum(given == "L" and got == "R" for given, got in zip(SCHEDULE, reads))
    left_errors = sum(given == "R" and got == "L" for given, got in zip(SCHEDULE, reads))
    if reads.count("L") + reads.count("R") >= 4 and abs(right_errors - left_errors) >= 2:
        return "right" if right_errors > left_errors else "left"
    return None


def sole_gaps(first):
    if len(first) != len(IDS) or any(c not in STATUS for c in first):
        raise ValueError("invalid original field roster or readings")
    indices = set()
    for start in range(0, len(IDS), 3):
        gaps = [i for i in range(start, start + 3) if STATUS[first[i]] != "delivered"]
        if len(gaps) == 1:
            indices.add(gaps[0])
    return indices


def allocation(first, unit, arm, probe_reads):
    unprobed = arm in ("A", SINGLE_GAP)
    if arm not in (*ARMS, SINGLE_GAP) or unprobed != (probe_reads is None):
        raise ValueError("unexpected probe evidence for this arm")
    if len(first) != len(IDS) or any(c not in STATUS for c in first):
        raise ValueError("invalid original field roster or readings")
    flag = detect(probe_reads) if probe_reads is not None else None
    reverse = arm == "P" and flag is not None
    statuses = [STATUS[c] for c in first]
    budget = N if unprobed else N - len(PROBES)
    salt = "probe-unit-" + unit
    if reverse:
        selected = audit_selection(statuses, budget, budget // 2, salt)[1]
    else:
        priority = sole_gaps(first) if arm == SINGLE_GAP else ()
        selected = selection(statuses, budget, salt, prioritize=True, priority_indices=priority)
    return flag, reverse, selected


def compact_answers(first, selected, second, reverse):
    if len(second) != len(selected) or any(c not in STATUS for c in second):
        raise ValueError("invalid retest readings")
    retests = dict(zip(selected, second))
    values = []
    for i, code in enumerate(first):
        retry = semantic(LABEL[retests.get(i, "-")], reverse)
        values.append(SYMBOL[final_label(LABEL[code], retry)])
    item = {"L": "C", "R": "B", "?": "?"}
    return [item[values[i]] + "".join(values[i+1:i+3]) for i in range(0, len(values), 3)]


def bound_session(session, arm, first_sha, probe_sha):
    pin = sha256(f"{session}/{arm}/{first_sha}/{probe_sha or '-'}".encode()).hexdigest()
    return f"{session}-{arm}-{pin}"


def ordered_probes(bank, session):
    if any(bank["other_source_packets"].values()):
        raise ValueError("unexpected probe source")
    codes = {}
    for event in bank["events"]:
        trial = event["trial_id"]
        if (event["session_id"] != session + "-probe" or event["source"] != "synthetic_fixture"
                or event["subject_id"] != "synthetic" or trial not in PROBES or trial in codes):
            raise ValueError("probe archive session, source or trial differs")
        codes[trial] = symbol(event)
    if set(codes) != set(PROBES):
        raise ValueError("missing probe")
    return "".join(codes[trial] for trial in PROBES)


def read(arm, first_dir, second_dir, probe_dir=None):
    first_bank, second_bank = consume(first_dir), consume(second_dir)
    session, indexed = index_bank(first_bank)
    second_session, retests = index_bank(second_bank)
    if not re.fullmatch(r"u[0-9]+-[0-9a-f]{12}", session) or set(indexed) != set(IDS):
        raise ValueError("invalid original archive")
    unit = session.split("-")[0][1:]
    first = "".join(symbol(indexed[trial]) for trial in IDS)
    probe_reads, probe_sha = None, None
    if probe_dir is not None:
        bank = consume(probe_dir)
        probe_reads = ordered_probes(bank, session)
        probe_sha = bank["archive_sha256"]
    flag, reverse, selected = allocation(first, unit, arm, probe_reads)
    first_sha = first_bank["archive_sha256"]
    if second_session != bound_session(session, arm, first_sha, probe_sha):
        raise ValueError("retest archive does not bind to the supplied inputs")
    if set(retests) != {IDS[i] for i in selected}:
        raise ValueError("wrong retest allocation")
    second = "".join(symbol(retests[IDS[i]]) for i in selected)
    return dict(id=f"{session}-{arm}", first=first, probe=probe_reads, retests=selected, second=second,
                flag=flag, reverse=reverse, answers=compact_answers(first, selected, second, reverse),
                first_sha=first_sha, probe_sha=probe_sha, second_sha=second_bank["archive_sha256"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("arm", choices=(*ARMS, SINGLE_GAP))
    cli.add_argument("first", type=Path)
    cli.add_argument("retest", type=Path)
    cli.add_argument("--probe", type=Path)
    args = cli.parse_args()
    try:
        result = read(args.arm, args.first, args.retest, args.probe)
    except (ValueError, OSError) as exc:
        cli.exit(2, f"probe reader: {exc}\n")
    print(json.dumps(result, separators=(",", ":")))
