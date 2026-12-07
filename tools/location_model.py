"""Machine-only test of temporal pooling in the existing location-probe protocol."""
import hashlib
import json

from tools.location_probe import HOLD, MAX_DELAY, MIN_DELAY, score
from tools.location_probe_check import fixture


A, B, BOTH = 1, 2, 3
DELAYS = range(MIN_DELAY, MAX_DELAY + 1)
PERIOD = 200


def repeat(cycle, length):
    return (cycle * ((length + len(cycle) - 1) // len(cycle)))[:length]


def matched_cycles():
    return bytes([BOTH])*100 + bytes(100), bytes([A])*100 + bytes([B])*100


def labels_at_probes(trace, window):
    """Locations seen on any tick in [t-window+1, t], for each legal probe onset t."""
    if not 1 <= window <= MIN_DELAY + 1 or len(trace) <= MAX_DELAY:
        raise ValueError("Need a complete observation window at every probe time")
    last_a = last_b = -window
    labels = bytearray()
    for t, mask in enumerate(trace[:MAX_DELAY + 1]):
        if mask & A:
            last_a = t
        if mask & B:
            last_b = t
        if t >= MIN_DELAY:
            labels.append((A if t-last_a < window else 0) | (B if t-last_b < window else 0))
    return bytes(labels)


def brief_events():
    cases = []
    for start in (0, 9000, 16000):
        for duration in (100, 500, 1000):
            trace = bytearray([A]) * HOLD
            trace[start:start+duration] = bytes([BOTH]) * duration
            hits = labels_at_probes(trace, 1).count(BOTH)
            p = hits / len(DELAYS)
            cases.append(dict(start_ms=start, duration_ms=duration, matching_onsets=hits,
                              detect_if_every_hold=1-(1-p)**6,
                              detect_if_one_hold=(3/4)*p))
    return cases


def switching_cases():
    cases = []
    for dwell in (50, 100, 250):
        trace = repeat(bytes([A])*dwell + bytes([B])*dwell, HOLD)
        for window in (1, 25, 100, 200):
            hits = labels_at_probes(trace, window).count(BOTH)
            p = hits / len(DELAYS)
            cases.append(dict(dwell_ms=dwell, window_ms=window, false_both_onsets=hits,
                              false_both_per_probe=p, any_false_both_in_six=1-(1-p)**6,
                              false_both_under_each_camera=(1-(1-p)**3)**2))
    return cases


def witness_record(labels):
    record = fixture([None]*6)
    for block in record["blocks"]:
        for phase in block["phases"]:
            phase["max_gap_ms"] = 1
            probe = phase["probe"]
            if probe is not None:
                shown = phase["start_ms"] + probe["delay_ms"]
                mask = labels[probe["delay_ms"] - MIN_DELAY]
                probe.update(shown_ms=shown, answer_ms=shown, closed_ms=shown,
                             answer=("other", "A", "B", "both")[mask])
    return record


def record_comparison(joint, alternating):
    labels = [labels_at_probes(repeat(cycle, HOLD), PERIOD) for cycle in (joint, alternating)]
    records = [witness_record(series) for series in labels]
    scored = [score(record) for record in records]
    raw_record = json.dumps(records[0], sort_keys=True, separators=(",", ":")).encode()
    digest = hashlib.sha256(raw_record).hexdigest()
    return dict(window_ms=PERIOD, equal_onsets=sum(x == y for x, y in zip(*labels)),
                both_onsets=[series.count(BOTH) for series in labels],
                identical_records=records[0] == records[1], identical_scores=scored[0] == scored[1],
                first_record_sha256=digest, scored_by_view=scored[0]["sampled"]["by_view"])


def active_ticks(cycle, bit):
    return {t for t, state in enumerate(cycle * 3) if state & bit}


def overlap_ticks(a, b):
    # Use only a whole interior cycle. Extra data on both sides cover shifts up to 100 ms.
    return sum(t in a and t in b for t in range(PERIOD, 2*PERIOD))


def marker_offset(a, b):
    """Two identifiable common timing events recorded on both clocks."""
    if len(a) != 2 or len(b) != 2 or a[1] <= a[0] or b[1]-a[1] != b[0]-a[0]:
        raise ValueError("Common markers do not support a single fixed offset")
    return b[0]-a[0]


def clock_test(joint, alternating):
    channels = [(active_ticks(cycle, A), active_ticks(cycle, B)) for cycle in (joint, alternating)]
    reference = [overlap_ticks(a, b) for a, b in channels]
    markers_a = (151, 449)
    observed = {}
    corrected_pairs = 0
    for offset in range(-100, 101):
        markers_b = tuple(t + offset for t in markers_a)
        estimated = marker_offset(markers_a, markers_b)
        raw, corrected = [], []
        for a, b in channels:
            logged_b = {t+offset for t in b}
            raw.append(overlap_ticks(a, logged_b))
            corrected.append(overlap_ticks(a, {t-estimated for t in logged_b}))
        observed[offset] = raw
        corrected_pairs += corrected == reference
    first_ambiguous = None
    for bound in range(101):
        within = [observed[i] for i in range(-bound, bound+1)]
        if min(pair[0] for pair in within) <= max(pair[1] for pair in within):
            first_ambiguous = bound
            break
    # Without the external clock marks, opposite 50 ms errors yield the same complete
    # two-channel trace on the interior cycle, including the order of its transitions.
    samples = range(PERIOD, 2*PERIOD)
    joint_trace = [(t in channels[0][0], t-50 in channels[0][1]) for t in samples]
    alternate_trace = [(t in channels[1][0], t+50 in channels[1][1]) for t in samples]
    return dict(cycle_ms=PERIOD, offset_range_ms=[-100, 100], reference_joint_ticks=reference,
                columns=["concurrent_then_idle", "alternating_only"],
                overlap_ticks_by_offset={k: observed[k] for k in (-100,-75,-50,-49,-25,0,25,49,50,75,100)},
                first_ambiguous_absolute_error_bound_ms=first_ambiguous,
                equal_unmarked_traces_joint_plus50_alternating_minus50=(joint_trace == alternate_trace),
                offsets_checked=len(observed), marker_corrected_pairs_matching_reference=corrected_pairs)


def run():
    joint, alternating = matched_cycles()
    return dict(source="machine_simulation", people=0, tick_ms=1, legal_onsets=len(DELAYS),
                brief_events=brief_events(), exclusive_switching=switching_cases(),
                report_equivalence=record_comparison(joint, alternating),
                two_channel_observation=clock_test(joint, alternating))


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
