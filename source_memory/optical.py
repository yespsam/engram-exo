"""Match two optical channels on one device clock against a browser pulse sequence."""
import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
from pathlib import Path
from statistics import median

from engram.cartridge import atomic_write
from .pipeline import exact, token

PROTOCOL = "exo-optical/1"
WIDTHS = (600, 800, 1000, 1200)
COLUMNS = ["session", "origin", "rate_hz", "sample", "probe", "corner"]


def finite(value):
    return type(value) in (float, int) and math.isfinite(value)


def validate_render(log):
    exact(log, {"protocol", "session", "render_origin", "pulses", "geometry", "site", "rig"})
    if (log["protocol"] != PROTOCOL or not token(log["session"])
            or log["render_origin"] not in ("browser", "synthetic")
            or log["site"] not in ("cue", "choices") or not isinstance(log["rig"], str)
            or not 1 <= len(log["rig"].strip()) <= 48):
        raise ValueError("invalid optical presentation metadata")
    geometry = log["geometry"]
    exact(geometry, {"viewport", "dpr", "probe_xy", "corner_xy"})
    for field in ("viewport", "probe_xy", "corner_xy"):
        pair = geometry[field]
        if not isinstance(pair, list) or len(pair) != 2 or not all(finite(n) for n in pair):
            raise ValueError("invalid probe geometry")
    if not finite(geometry["dpr"]) or geometry["dpr"] <= 0:
        raise ValueError("invalid device pixel ratio")
    for coord in ("probe_xy", "corner_xy"):
        if any(n < 23 or n > extent-23 for n, extent in zip(geometry[coord], geometry["viewport"])):
            raise ValueError("optical patch extends outside viewport")
    pulses = log["pulses"]
    if not isinstance(pulses, list) or len(pulses) != 16:
        raise ValueError("expected 16 completed browser pulses")
    previous = -1
    widths = Counter()
    for p in pulses:
        exact(p, {"requested_ms", "rise_frame_ms", "fall_frame_ms"})
        rise, fall = p["rise_frame_ms"], p["fall_frame_ms"]
        if (not finite(rise) or not finite(fall) or rise < 0 or not previous < rise < fall
                or p["requested_ms"] not in WIDTHS):
            raise ValueError("invalid pulse width or frame order")
        previous = fall
        widths[p["requested_ms"]] += 1
    if widths != Counter({width: 4 for width in WIDTHS}):
        raise ValueError("incomplete pulse sequence")


def scan(stream, session):
    reader = csv.DictReader(stream)
    if reader.fieldnames != COLUMNS:
        raise ValueError("expected CSV header " + ",".join(COLUMNS))
    rises = [None, None]
    pulses = [[], []]
    source = rate = None
    count = 0
    for idx, row in enumerate(reader):
        if None in row or row["session"] != session or int(row["sample"]) != idx:
            raise ValueError(f"wrong session, gap or duplicated sample at row {idx}")
        row_rate = int(row["rate_hz"])
        if idx == 0:
            source, rate = row["origin"], row_rate
        if (source not in ("sensor", "synthetic") or row["origin"] != source
                or row_rate != rate or not 16 <= rate <= 100000):
            raise ValueError("invalid or changing capture source or sample rate")
        for channel, field in enumerate(("probe", "corner")):
            level = row[field]
            if level not in ("0", "1") or (idx == 0 and level != "0"):
                raise ValueError(f"{field}: expected a binary signal starting low")
            if level == "1" and rises[channel] is None:
                rises[channel] = idx
            elif level == "0" and rises[channel] is not None:
                pulses[channel].append((rises[channel], idx))
                if len(pulses[channel]) > 16:
                    raise ValueError(f"{field}: extra pulse")
                rises[channel] = None
        count = idx + 1
    if any(x is not None for x in rises) or any(len(x) != 16 for x in pulses):
        raise ValueError("incomplete recording: expected 16 closed pulses on each channel")
    return pulses[0], pulses[1], source, rate, count


def summary(values):
    middle = median(values)
    return {"median_ms": round(middle, 5), "mad_ms": round(median(abs(x-middle) for x in values), 5),
            "min_ms": round(min(values), 5), "max_ms": round(max(values), 5),
            "max_abs_ms": round(max(abs(x) for x in values), 5)}


def analyze(log, stream):
    validate_render(log)
    probe, corner, origin, rate, count = scan(stream, log["session"])
    if origin == "sensor" and log["render_origin"] != "browser":
        raise ValueError("sensor recording requires a completed browser log")
    tick = 1000 / rate
    tolerance = 100 + 2*tick  # Identification tolerance, not an acceptance limit for display lag.
    rows = []
    last_stop = -1
    previous_frame = previous_corner = None
    for i, (p, c, render) in enumerate(zip(probe, corner, log["pulses"])):
        if min(p[0],c[0]) <= last_stop or max(p[0],c[0]) >= min(p[1],c[1]):
            raise ValueError(f"pulse {i+1}: ambiguous probe/corner pairing")
        last_stop = max(p[1],c[1])
        browser_rise, browser_fall = render["rise_frame_ms"], render["fall_frame_ms"]
        frame_width = browser_fall-browser_rise
        if abs((c[1]-c[0])*tick-frame_width) > tolerance:
            raise ValueError(f"pulse {i+1}: measured width does not match browser sequence")
        if previous_frame is not None and abs((c[0]-previous_corner)*tick-(browser_rise-previous_frame)) > tolerance:
            raise ValueError(f"pulse {i+1}: measured spacing does not match browser sequence")
        previous_corner, previous_frame = c[0], browser_rise
        rows.append({"pulse": i+1, "probe_edges": list(p), "corner_edges": list(c),
                     "rise_delta_samples": p[0]-c[0], "fall_delta_samples": p[1]-c[1],
                     "requested_ms": render["requested_ms"], "browser_width_ms": round(frame_width, 5)})
    return {"protocol": PROTOCOL, "session": log["session"], "rig": log["rig"], "site": log["site"],
            "geometry": log["geometry"], "capture_origin": origin, "render_origin": log["render_origin"],
            "rate_hz": rate, "sample_period_ms": round(tick, 6), "samples": count,
            "rise_probe_minus_corner": summary([r["rise_delta_samples"]*tick for r in rows]),
            "fall_probe_minus_corner": summary([r["fall_delta_samples"]*tick for r in rows]),
            "corner_width_minus_requested": summary([(r["corner_edges"][1]-r["corner_edges"][0])*tick
                                                       - r["requested_ms"] for r in rows]),
            "pulses": rows}


def fixture_log():
    pulses = []
    start = 700
    for width in WIDTHS * 4:
        pulses.append({"requested_ms": width, "rise_frame_ms": start, "fall_frame_ms": start+width})
        start += width + 700
    return {"protocol": PROTOCOL, "session":"0123456789abcdef", "rig":"software-fixture",
            "site":"cue", "render_origin":"synthetic", "pulses":pulses,
            "geometry":{"viewport":[1000,800], "dpr":1, "probe_xy":[500,400], "corner_xy":[977,777]}}


def write_fixture(log, stream, rate=1000):
    """Inject deterministic offsets in samples into two simulated sensor channels."""
    validate_render(log)
    if type(rate) is not int or not 16 <= rate <= 100000:
        raise ValueError("invalid fixture sample rate")
    transitions = {"probe": {}, "corner": {}}
    base = log["pulses"][0]["rise_frame_ms"]
    for i, p in enumerate(log["pulses"]):
        jitter = (-1, 0, 1, 0)[i % 4]
        for key, level, shift in (("rise_frame_ms", 1, 3+jitter), ("fall_frame_ms", 0, -2+jitter)):
            idx = round((p[key]-base+500)*rate/1000)
            transitions["corner"][idx] = level
            transitions["probe"][idx+shift] = level
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(COLUMNS)
    probe = corner = 0
    end = max(max(t) for t in transitions.values()) + max(2, rate//4)
    if end > rate * 300:
        raise ValueError("fixture exceeds five minutes; inspect the render timing")
    for idx in range(end):
        probe = transitions["probe"].get(idx, probe)
        corner = transitions["corner"].get(idx, corner)
        writer.writerow([log["session"], "synthetic", rate, idx, probe, corner])


def analyze_files(render_path, samples_path, out):
    if out.resolve() in {render_path.resolve(), samples_path.resolve()}:
        raise ValueError("output must differ from input files")
    raw_render = render_path.read_bytes()
    log = json.loads(raw_render)
    checksum = hashlib.sha256()
    def lines(data):
        for line in data:
            checksum.update(line)
            yield line.decode("utf-8")
    with samples_path.open("rb") as data:
        result = analyze(log, lines(data))
    result["input_sha256"] = {"render": hashlib.sha256(raw_render).hexdigest(), "samples": checksum.hexdigest()}
    atomic_write(out, (json.dumps(result, indent=2, ensure_ascii=False)+"\n").encode())
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    check = commands.add_parser("analyze")
    for name in ("render", "samples", "out"):
        check.add_argument(name, type=Path)
    sim = commands.add_parser("demo")
    sim.add_argument("directory", type=Path)
    sim.add_argument("--render", type=Path, help="drive the synthetic fixture with a real browser log")
    args = cli.parse_args()
    try:
        if args.action == "demo":
            args.directory.mkdir(parents=True, exist_ok=True)
            render = args.render or args.directory/"fixture-render.json"
            if args.render is None:
                atomic_write(render, (json.dumps(fixture_log(), indent=2)+"\n").encode())
            log = json.loads(render.read_bytes())
            samples, out = args.directory/"fixture-samples.csv", args.directory/"fixture-report.json"
            if render.resolve() in (samples.resolve(), out.resolve()):
                raise ValueError("fixture outputs must differ from render input")
            stream = io.StringIO()
            write_fixture(log, stream)
            atomic_write(samples, stream.getvalue().encode("utf-8"))
        else:
            render, samples, out = args.render, args.samples, args.out
        result = analyze_files(render, samples, out)
        print(json.dumps({k:v for k,v in result.items() if k not in ("pulses", "input_sha256","geometry")}, indent=2))
    except (ValueError, OSError, TypeError, KeyError, csv.Error) as error:
        cli.exit(2, f"optical: {error}\n")


if __name__ == "__main__":
    main()
