"""Reserve a fixed share of retests for already delivered answers."""
from hashlib import sha256


def audit_selection(statuses, budget, quota, seed):
    if not 0 <= quota <= budget <= len(statuses):
        raise ValueError("invalid audit quota or retest budget")
    rank = sorted(range(len(statuses)), key=lambda i: sha256(f"retest:{seed}:{i}".encode()).digest())
    audits = [i for i in rank if statuses[i] == "delivered"][:quota]
    reserved = set(audits)
    remaining = [i for i in rank if i not in reserved]
    remaining.sort(key=lambda i: statuses[i] != "retry")
    return sorted(audits), sorted(audits + remaining[:budget - len(audits)])


def semantic(label, reverse):
    if label is None or not reverse:
        return label
    return {"left": "right", "right": "left"}[label]


BATCHES = {"initial": range(45101, 45109), "replication": range(45201, 45209)}
CONDITIONS = ("baseline", "bias", "dropout_run", "fade")
TRIALS = 60
BUDGET = 20
AUDITS = 10
