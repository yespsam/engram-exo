"""Public batch roster and within-pair interventions for recorded valence."""
from hashlib import sha256
import json
from random import Random

from engram.probe_reader import LABEL, STATUS, SYMBOL, allocation
from engram.retest_policy import final_label

BATCHES = {"initial": range(55101, 55109), "replication": range(55201, 55209)}
CONDITIONS = ("intact", "shuffled", "missing")
LOGS = ("decisions.jsonl", "reports.jsonl", "interventions.jsonl", "transmissions.jsonl")


def schedule(seed):
    rng = Random(f"event-affect/visits/{seed}")
    items = [(pair, v) for pair in range(32) for v in range(2)]
    rng.shuffle(items)
    seen = [[] for _ in range(32)]
    events = []
    for slot, (pair, valence) in enumerate(items):
        seen[pair].append(slot)
        events.append([pair//16, (pair//8)%2, valence])
    switch = Random(f"event-affect/switch/{seed}")
    drop = Random(f"event-affect/drop/{seed}")
    moved, missing = [], []
    for group in range(4):
        pairs = list(range(8*group, 8*group+8))
        moved.extend(switch.sample(pairs, 4))
        missing.extend(drop.choice(seen[k]) for k in drop.sample(pairs, 4))
    return events, dict(pairs=seen, swapped_pairs=sorted(moved), missing_slots=sorted(missing))


def reassociate(original, design):
    shifted = [row.copy() for row in original]
    for pair in design["swapped_pairs"]:
        a,b = design["pairs"][pair]
        shifted[a][2], shifted[b][2] = original[b][2], original[a][2]
    return shifted


def merged(trace, seed):
    first, selected, second = (trace[k] for k in ("first","selected","second"))
    if (selected != allocation(first, str(seed), "A", None)[2] or len(first)+len(selected) != 256
            or len(second) != len(selected) or any(c not in STATUS for c in second)):
        raise ValueError("original A allocation, retest readings or budget differ")
    extra = dict(zip(selected, second))
    return "".join(SYMBOL[final_label(LABEL[c], LABEL[extra.get(i,"-")])] for i,c in enumerate(first))


def erase(codes, slots):
    out = list(codes)
    for slot in slots:
        out[3*slot+2] = "?"
    return "".join(out)


def checked_logs(directory, receipt):
    raw = {n:(directory/n).read_bytes() for n in LOGS}
    if json.loads(receipt.read_bytes()) != {n:sha256(data).hexdigest() for n,data in raw.items()}:
        raise ValueError("decision, original report, intervention or transmission digest differs")
    return [[json.loads(line) for line in data.splitlines()] for data in raw.values()]
