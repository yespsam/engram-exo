"""Attribute published binding errors using only the opened, hash-pinned JSONL records."""
from hashlib import sha256
import json
from operator import itemgetter
from pathlib import Path
import re
import subprocess
import sys

from tools.event_affect_design import BATCHES, LOGS, merged, reassociate

ROOT = Path(__file__).resolve().parents[1]
STUDY = Path("docs/event-affect-binding")
SEAL = "78166c48b33dbc508f9373c30a640c87ceada78b"
ARMS = ("intact", "shuffled")
# Published (wrong feeling, event correct and feeling answered). Reconciliation only.
PUBLISHED = {
    "initial": {"intact": (18, 231), "shuffled": (27, 239)},
    "replication": {"intact": (20, 224), "shuffled": (23, 225)},
}
VOCAB = (("cup", "ball"), ("left", "right"), ("unpleasant", "pleasant"))
FIELDS = ("object", "position", "feeling")
CLASSES = ("channel", "reader_other_visit", "undetermined")


def verified_logs():
    message = subprocess.check_output(
        ["git", "show", "-s", "--format=%B", SEAL], cwd=ROOT, text=True
    )
    pins = {path: digest for digest, path in re.findall(r"^([0-9a-f]{64})  (\S+)$", message, re.M)}
    raw, verified = {}, {}
    for batch in BATCHES:
        folder = STUDY / batch
        receipt = (ROOT / folder / "receipt.json").read_bytes()
        if sha256(receipt).hexdigest() != pins.get(str(folder / "receipt.json")):
            raise ValueError(f"{folder}/receipt.json differs from sealing commit")
        receipt_pins = json.loads(receipt)
        if set(receipt_pins) != set(LOGS):
            raise ValueError(f"{folder}/receipt.json has unexpected file roster")
        raw[batch], verified[batch] = {}, {}
        for name in LOGS:
            path = folder / name
            data = (ROOT / path).read_bytes()
            digest = sha256(data).hexdigest()
            if digest != pins.get(str(path)) or digest != receipt_pins[name]:
                raise ValueError(f"{path}: SHA-256 differs from commit or receipt")
            raw[batch][name], verified[batch][name] = data, digest
    # Parse the very same bytes, only after both batches pass the integrity check.
    logs = {b: {name: [json.loads(line) for line in data.splitlines()]
                for name, data in files.items()} for b, files in raw.items()}
    return logs, verified


def index(rows, *fields):
    key = itemgetter(*fields)
    records = {key(row): row for row in rows}
    if len(records) != len(rows):
        raise ValueError(f"duplicate record for {fields}")
    return records


def summarize(batch, logs):
    reports, interventions, traces = (
        index(logs[name + ".jsonl"], "seed") for name in ("reports", "interventions", "transmissions")
    )
    decisions = index(logs["decisions.jsonl"], "seed", "condition")
    seeds = BATCHES[batch]
    if (any(set(d) != set(seeds) for d in (reports, interventions, traces))
            or set(decisions) != {(s, arm) for s in seeds for arm in (*ARMS, "missing")}):
        raise ValueError(f"{batch}: unexpected scene or condition roster")
    groups = {
        arm: {site: dict(visits=0, eligible=0, **dict.fromkeys(CLASSES, 0))
              for site in ("changed", "unchanged")} for arm in ARMS
    }
    matches = {arm: dict.fromkeys(FIELDS, 0) for arm in ARMS}
    errors = []
    for seed in seeds:
        old = reports[seed]["visits"]
        design = interventions[seed]
        if len(old) != 64 or old != design["environment"]:
            raise ValueError(f"{seed}: old report and logged event schedule differ")
        shifted = reassociate(old, design)
        mates = {i: j for a, b in design["pairs"] for i, j in ((a, b), (b, a))}
        for arm in ARMS:
            trace = traces[seed][arm]
            codes = merged(trace, seed)  # Checks the logged 64 retests against conflict-first A.
            retests = dict(zip(trace["selected"], trace["second"]))
            read = decisions[seed, arm]["read"]
            if (len(codes) != 3 * len(old) or len(read["visits"]) != len(old)
                    or read["files"] != traces[seed]["files"][arm]):
                raise ValueError(f"{seed}/{arm}: visit roster or recorded archive digests differ")
            for i, answer in enumerate(read["visits"]):
                changed = old[i][2] != shifted[i][2]
                group = groups[arm]["changed" if changed else "unchanged"]
                target = (shifted if arm == "shuffled" else old)[i]
                expected = [labels[bit] for labels, bit in zip(VOCAB, target)]
                start = 3 * i
                own = [None if c == "?" else labels["LR".index(c)]
                       for c, labels in zip(codes[start:start + 3], VOCAB)]
                group["visits"] += 1
                for field, value in zip(FIELDS, own):
                    matches[arm][field] += int(answer[field] == value)
                if [answer["object"], answer["position"]] != expected[:2] or answer["feeling"] is None:
                    continue
                group["eligible"] += 1
                if answer["feeling"] == expected[2]:
                    continue
                # Decisions contain values but no source pointer. A mismatch with the
                # own slot alone cannot identify another visit with a binary feeling.
                category = "channel" if own[2] == answer["feeling"] else "undetermined"
                group[category] += 1
                slot = start + 2
                errors.append(dict(
                    condition=arm, seed=seed, visit=i, feeling_slot=slot,
                    swap_site=changed, paired_visit=mates[i],
                    event=expected[:2], old_feeling=VOCAB[2][old[i][2]],
                    intended_feeling=expected[2], first=trace["first"][slot],
                    retest=retests.get(slot), merged_feeling=own[2],
                    reader_feeling=answer["feeling"], category=category,
                ))
    for arm, sites in groups.items():
        wrong = sum(group[k] for group in sites.values() for k in CLASSES)
        eligible = sum(group["eligible"] for group in sites.values())
        if (wrong, eligible) != PUBLISHED[batch][arm]:
            raise ValueError(f"{batch}/{arm}: reconstructed {(wrong, eligible)} "
                             f"differs from published {PUBLISHED[batch][arm]}")
    return dict(by_condition=groups, own_slot_matches=matches, wrong_visits=errors)


def main():
    logs, pins = verified_logs()
    batches = {batch: summarize(batch, files) for batch, files in logs.items()}
    print(json.dumps(dict(seal=SEAL, sha256=pins, batches=batches), indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(f"event-affect attribution: {exc}")
