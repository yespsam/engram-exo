"""Bound simultaneous activity from two incomplete recordings with precise shared markers."""
import json
import sys


SCHEMA = "exo-drift-handoff/1"
LOW_STEP_US = 990
HIGH_STEP_US = 1010
A_TICK_US = 1000


def validate(packet):
    if not isinstance(packet, dict) or set(packet) != {"schema", "a", "b", "markers"}:
        raise ValueError("Expected only channels and markers for drift handoff v1")
    if packet["schema"] != SCHEMA:
        raise ValueError("Unsupported drift handoff schema")
    a, b, markers = packet["a"], packet["b"], packet["markers"]
    if any(not isinstance(s, str) or not s or set(s) - set("01?") for s in (a, b)):
        raise ValueError("Each sampling slot must be 0, 1 or explicitly unknown")
    if not isinstance(markers, list):
        raise ValueError("Expected a list of common markers")
    previous = None
    for mark in markers:
        if not isinstance(mark, list) or len(mark) != 2 or any(type(x) is not int for x in mark):
            raise ValueError("Markers must contain integer B ticks and reference microseconds")
        tick, ref_us = mark
        end_us = len(a) * A_TICK_US
        if not (0 <= tick <= len(b) and 0 <= ref_us <= end_us) or (ref_us == end_us and tick < len(b)):
            raise ValueError("Marker outside the capture")
        if previous is not None:
            steps, delta = tick - previous[0], ref_us - previous[1]
            if steps <= 0 or not LOW_STEP_US * steps <= delta <= HIGH_STEP_US * steps:
                raise ValueError("Markers violate ordering or the declared clock rate bound")
        previous = mark


def reference_windows(markers, count):
    """Yield inclusive feasible A-cell endpoints and the nominal interpolated A cell."""
    right = 0
    for tick in range(count):
        while right < len(markers) and markers[right][0] < tick:
            right += 1
        if right < len(markers) and markers[right][0] == tick:
            cell = markers[right][1] // A_TICK_US
            yield cell, cell, cell
        elif right == 0 or right == len(markers):
            yield None
        else:
            b0, a0 = markers[right-1]
            b1, a1 = markers[right]
            elapsed, remaining = tick-b0, b1-tick
            earliest = max(a0 + LOW_STEP_US*elapsed, a1 - HIGH_STEP_US*remaining)
            latest = min(a0 + HIGH_STEP_US*elapsed, a1 - LOW_STEP_US*remaining)
            nominal = (a0 * remaining + a1 * elapsed) // ((b1-b0) * A_TICK_US)
            yield earliest // A_TICK_US, latest // A_TICK_US, nominal


def receive(packet):
    validate(packet)
    a, b = packet["a"], packet["b"]
    zeros, ones = [0], [0]
    for bit in a:
        zeros.append(zeros[-1] + (bit == "0"))
        ones.append(ones[-1] + (bit == "1"))
    lower = upper = nominal_both = nominal_pairs = unbracketed = 0
    same = opposite = 0
    for bit, window in zip(b, reference_windows(packet["markers"], len(b))):
        if window is None:
            must_be_on, could_be_on = False, True
            unbracketed += 1
        else:
            first, last, nominal = window
            width = last-first+1
            must_be_on = ones[last+1]-ones[first] == width
            could_be_on = zeros[last+1]-zeros[first] < width
            if bit != "?" and a[nominal] != "?":
                nominal_pairs += 1
                nominal_both += bit == a[nominal] == "1"
        lower += bit == "1" and must_be_on
        upper += bit != "0" and could_be_on
        if bit != "?" and must_be_on == could_be_on:
            if (bit == "1") == must_be_on:
                same += 1
            else:
                opposite += 1
    ruled_out = []
    if opposite:
        ruled_out.append("equal")
    if same:
        ruled_out.append("complement")
    if lower:
        verdict = "overlap_witnessed"
    elif upper == 0:
        verdict = "overlap_excluded_on_b_ticks"
    else:
        verdict = "insufficient_evidence"
    return dict(b_ticks=len(b), missing_a=a.count("?"), missing_b=b.count("?"),
                unbracketed_b_ticks=unbracketed, nominal_known_pairs=nominal_pairs,
                nominal_both=nominal_both, lower=lower, upper=upper, verdict=verdict,
                equal_known_pairs=same, opposite_known_pairs=opposite, ruled_out=ruled_out)


if __name__ == "__main__":
    print(json.dumps(receive(json.load(sys.stdin)), sort_keys=True))
