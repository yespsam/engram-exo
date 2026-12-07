"""Read the two synthetic machines' reports and synchronous channels through simulated NOR."""
import argparse
import hashlib
import json
import subprocess
import sys

from tools.location_model import A, B, PERIOD, labels_at_probes, matched_cycles, repeat, witness_record
from tools.location_probe import HOLD, score


def receive(kind, packet):
    if kind == "reports":
        if packet["source"] != "synthetic":
            raise ValueError("Expected a synthetic report")
        return score(packet)["sampled"]["by_view"]
    if (kind != "channels" or set(packet) != {"tick_ms", "a", "b"}
            or type(packet["tick_ms"]) is not int or packet["tick_ms"] != 1):
        raise ValueError("Expected two synchronous 1 ms binary channels")
    a, b = packet["a"], packet["b"]
    if any(not isinstance(s, str) or len(s) != HOLD or set(s)-{"0", "1"} for s in (a, b)):
        raise ValueError("Invalid binary channel")
    return dict(samples=len(a), a_ms=a.count("1"), b_ms=b.count("1"),
                joint_ms=sum(x == y == "1" for x, y in zip(a, b)))


def handoff():
    from tools.wave_archive import nor_roundtrip

    result = {}
    for name, cycle in zip(("concurrent_then_idle", "alternating_only"), matched_cycles()):
        trace = repeat(cycle, HOLD)
        packets = {
            "reports": witness_record(labels_at_probes(trace, PERIOD)),
            "channels": dict(tick_ms=1, a="".join("1" if v & A else "0" for v in trace),
                             b="".join("1" if v & B else "0" for v in trace))}
        result[name] = {}
        for kind, packet in packets.items():
            raw = json.dumps(packet, sort_keys=True, separators=(",", ":")).encode()
            readback = nor_roundtrip(raw)
            reply = subprocess.check_output(
                [sys.executable, "-m", "tools.location_model_handoff", "--receive", kind], input=readback)
            if readback != raw:
                raise ValueError("Simulated flash readback differs from source packet")
            result[name][kind] = dict(bytes=len(raw), sha256=hashlib.sha256(readback).hexdigest(),
                                      receiver=json.loads(reply))
    return dict(source="machine_simulation", people=0, storage="simulated_NOR", cases=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receive", choices=("reports", "channels"))
    args = parser.parse_args()
    output = receive(args.receive, json.load(sys.stdin)) if args.receive else handoff()
    print(json.dumps(output, indent=2))
