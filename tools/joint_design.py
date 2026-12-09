"""Fixed paired interventions, whole-archive A allocation and sealed log roster."""
from hashlib import sha256
import json
from random import Random

from engram.joint_reader import N_FIELDS, VISITS
from engram.probe_reader import LABEL, STATUS, SYMBOL
from engram.retest_policy import final_label, selection

BATCHES = {"initial": range(56101, 56109), "replication": range(56201, 56209)}
CONDITIONS = ("intact", "swap", "shuffled", "missing", "unlinked")
LOGS = ("decisions.jsonl", "events.jsonl", "deliveries.jsonl", "transmissions.jsonl")


def interventions(seed, stream):
    swap = Random(f"joint/swap/{seed}/{stream}")
    drop = Random(f"joint/missing/{seed}/{stream}")
    changed, missing = [], []
    for cue in (0, 1):
        firsts = [4*block + 2*cue for block in range(16)]
        for i in swap.sample(firsts, 8):
            changed.extend((i, i+1))
        missing.extend(i + drop.randrange(2) for i in drop.sample(firsts, 8))
    return sorted(changed), sorted(missing)


def selected(first, seed):
    if len(first) != N_FIELDS or set(first) - STATUS.keys():
        raise ValueError("invalid first readings")
    return selection([STATUS[c] for c in first], 64, f"probe-unit-{seed}", prioritize=True)


def merged(trace, seed):
    first, indices, second = (trace[k] for k in ("first", "selected", "second"))
    if indices != selected(first, seed) or len(second) != len(indices) or set(second) - STATUS.keys():
        raise ValueError("unexpected conflict-first A retests")
    retest = dict(zip(indices, second))
    return "".join(SYMBOL[final_label(LABEL[c], LABEL[retest.get(i, "-")])] for i, c in enumerate(first))


def erase(codes, missing):
    fields = list(codes)
    for i in missing:
        fields[4*i + 3] = "?"
    return "".join(fields)


def archive_codes(tx, seed):
    intact = merged(tx["intact"], seed)
    return dict(intact=intact, shuffled=merged(tx["shuffled"], seed), missing=erase(intact, tx["missing"]))


def checked(directory, receipts):
    data = {name: (directory/name).read_bytes() for name in LOGS}
    if json.loads((receipts/"receipt.json").read_bytes()) != {n: sha256(d).hexdigest() for n,d in data.items()}:
        raise ValueError("sealed joint logs differ from receipt")
    return [list(map(json.loads, data[n].splitlines())) for n in LOGS]
