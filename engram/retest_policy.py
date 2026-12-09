"""Allocate exactly the prescribed retests; defer the final action until both readings are available."""
from hashlib import sha256


def selection(statuses, budget, seed, *, prioritize, priority_indices=()):
    if not 0 <= budget <= len(statuses):
        raise ValueError("retest budget exceeds original trials")
    # The same blinded permutation breaks ties and defines the random control.
    rank = sorted(range(len(statuses)), key=lambda i: sha256(f"retest:{seed}:{i}".encode()).digest())
    if prioritize:
        rank.sort(key=lambda i: statuses[i] != "retry")
    if priority_indices:
        rank.sort(key=lambda i: i not in priority_indices)
    return sorted(rank[:budget])


def final_label(first, second):
    if first is None:
        return second
    if second is None or second == first:
        return first
    return None
