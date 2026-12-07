"""Blind scoring for the two registered seven-tick game handoff models."""
import json
import sys
from itertools import combinations


def compatible(observations, transfers):
    return all(new == sum(step <= tick for step in transfers) and old == 3 - new
               for tick, old, new in observations)


def classify(packet):
    if set(packet) == {"behavior"}:
        # Both models implement the same complete character at every observation.
        return "insufficient"
    if set(packet) != {"probes"}:
        raise ValueError("Expected anonymous observations only")
    rows = packet["probes"]
    previous = -1
    for row in rows:
        if len(row) != 3 or any(type(value) is not int for value in row):
            raise ValueError("Invalid observation")
        tick, old, new = row
        if not previous < tick <= 6 or not (0 <= old <= 3 and 0 <= new <= 3):
            raise ValueError("Observation outside the registered schedule")
        previous = tick
    gradual = any(compatible(rows, steps) for steps in combinations(range(1, 7), 3))
    restart = any(compatible(rows, (tick, tick, tick)) for tick in range(1, 7))
    if gradual and restart:
        return "insufficient"
    if gradual:
        return "gradual"
    if restart:
        return "restart"
    raise ValueError("Neither registered model explains these observations")


if __name__ == "__main__":
    print(json.dumps([classify(packet) for packet in json.load(sys.stdin)]))
