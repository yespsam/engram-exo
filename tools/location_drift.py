"""Stress-test the evidence retained at a machine-to-machine handoff. All states are synthetic."""
import hashlib
import json
import subprocess
import sys
from collections import Counter

from tools.drift_receiver import A_TICK_US, SCHEMA, receive
from tools.location_model import A, B, PERIOD, matched_cycles, repeat
from tools.location_probe import HOLD


CLOCKS = {"shared": (1000, 1000), "fast": (1005, 1005), "slow": (995, 995),
          "fast_then_slow": (1010, 990), "slow_then_fast": (990, 1010)}
GAPS = (20000, 5000, 1000, 100)
SHORT_START = 10000


def reference_times(clock):
    first, second = CLOCKS[clock]
    half = HOLD // 2
    return [min(i, half)*first + max(0, i-half)*second for i in range(HOLD+1)]


def capture(clock, model):
    times = reference_times(clock)
    n = (times[-1]+A_TICK_US-1) // A_TICK_US
    joint, alternating = matched_cycles()
    if model == "equal":
        states = repeat(joint, n)
    elif model in ("complement", "one_joint_cycle"):
        states = bytearray(repeat(alternating, n))
        if model == "one_joint_cycle":
            states[SHORT_START:SHORT_START+PERIOD] = joint
    else:
        raise ValueError("Unexpected source model")
    cells = [t // A_TICK_US for t in times[:-1]]
    a = "".join("1" if s & A else "0" for s in states)
    b = "".join("1" if states[c] & B else "0" for c in cells)
    truth = sum(a[c] == bit == "1" for c, bit in zip(cells, b))
    return times, a, b, truth


def drop_slots(channel, slots):
    chars = list(channel)
    for i in slots:
        chars[i] = "?"
    return "".join(chars)


def packet(times, a, b, gap):
    if HOLD % gap:
        raise ValueError("Fixture spacing must include the final marker")
    return dict(schema=SCHEMA, a=a, b=b, markers=[[i, times[i]] for i in range(0, HOLD+1, gap)])


def contained(inner, outer):
    return outer["lower"] <= inner["lower"] <= inner["upper"] <= outer["upper"]


def grid():
    rows = []
    verdicts = Counter()
    naive_false_positive = 0
    for clock in CLOCKS:
        for model in ("equal", "complement"):
            times, a, b, truth = capture(clock, model)
            channels = {"none": b, "spaced": drop_slots(b, range(7, HOLD, 20)),
                        "burst": drop_slots(b, range(9900, 10900))}
            previous = {}
            for gap in GAPS:
                results = {}
                for loss, observed in channels.items():
                    result = receive(packet(times, a, observed, gap))
                    if not result["lower"] <= truth <= result["upper"] or model in result["ruled_out"]:
                        raise ValueError("Receiver contradicted the independently held source state")
                    if loss in previous and not contained(result, previous[loss]):
                        raise ValueError("Extra clock markers widened the overlap interval")
                    results[loss] = result
                    verdicts[result["verdict"]] += 1
                    naive_false_positive += truth == 0 and result["nominal_both"] > 0
                    rows.append([clock, model, gap, loss, truth, result["nominal_known_pairs"],
                                 result["nominal_both"], result["lower"], result["upper"], result["ruled_out"]])
                if not all(contained(results["none"], with_loss) for with_loss in results.values()):
                    raise ValueError("Erasing observations narrowed the overlap interval")
                previous = results
    return dict(columns=["clock", "model", "marker_spacing_b_ticks", "loss", "true_both",
                         "nominal_known_pairs", "nominal_both", "lower", "upper", "ruled_out"],
                rows=rows, bounds_checked=len(rows), verdicts=dict(verdicts),
                zero_overlap_cases_with_positive_nominal_count=naive_false_positive)


def flash_witnesses():
    from tools.wave_archive import nor_roundtrip

    rows = []
    recovered = {}
    for model in ("complement", "one_joint_cycle"):
        times, a, b, truth = capture("shared", model)
        for name, start in (("at_event", SHORT_START), ("elsewhere", 12000)):
            handoff = packet(times, a, drop_slots(b, range(start, start+PERIOD)), 100)
            raw = json.dumps(handoff, sort_keys=True, separators=(",", ":")).encode()
            readback = nor_roundtrip(raw)
            if raw != readback:
                raise ValueError("Flash readback differs from the input")
            result = json.loads(subprocess.check_output(
                [sys.executable, "-m", "tools.drift_receiver"], input=readback))
            if not result["lower"] <= truth <= result["upper"]:
                raise ValueError("Receiver contradicted source truth")
            recovered[model, name] = readback
            rows.append(dict(model=model, missing=name, source_joint_ticks=truth,
                             sha256=hashlib.sha256(readback).hexdigest(), receiver=result))
    identical = {loss: recovered["complement", loss] == recovered["one_joint_cycle", loss]
                 for loss in ("at_event", "elsewhere")}
    return dict(simulated_storage="NOR", identical_packets_by_loss=identical, cases=rows)


if __name__ == "__main__":
    print(json.dumps(dict(source="machine_simulation", people=0, grid=grid(),
                          short_event_handoff=flash_witnesses()), indent=2))
