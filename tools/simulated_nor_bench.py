"""Run the NOR_BENCH procedure exclusively against locked file-backed SPI cartridges."""
import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from chip import spi
from engram.cartridge import CAPACITY, PAGE, atomic_write
from tools.nor_faults import FaultTransfer

BUILD = Path("build")
PACKETS = BUILD / "active-packet-demo"
SIDECAR = PACKETS / "input/packets.asend.jsonl"
MANIFEST = PACKETS / "input/archive.manifest.json"
ERASED = b"\xff" * PAGE
OFF_NS = 5_000_000_000
FAULTS = {
    "wrong_jedec": "unexpected JEDEC ID",
    "stuck_busy": "NOR busy timeout",
    "wel_clear": "write-enable latch is clear",
    "occupied": "occupied page at",
    "short_read": "incomplete NOR read",
    "page_verify": "page readback failed",
    "final_compare": "bank readback failed",
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def save(path, value):
    atomic_write(path, (json.dumps(value, indent=2, allow_nan=False) + "\n").encode())


def command(*args):
    return subprocess.run(list(map(str, args)), capture_output=True)


def succeeded(result):
    if result.returncode:
        raise ValueError(f"{result.args}: {result.stderr.decode(errors='replace')}")
    return result


def module(name, *args):
    return command(sys.executable, "-m", name, *args)


def file_spi(action, path, bank):
    args = [] if path is None else [path]
    return module("chip.spi", action, *args, "--file-bank", bank)


def outcome(result):
    return dict(exit=result.returncode, stdout_bytes=len(result.stdout),
                stderr=result.stderr.decode(errors="replace").strip())


def jedec(model):
    return bytes(model.transfer([0x9f, 0, 0, 0])[1:]).hex(" ").upper()


def disconnect(model):
    model.power_off()
    start = time.monotonic_ns()
    try:
        model.transfer([0x9f, 0, 0, 0])
    except OSError as exc:
        require(str(exc) == "file SPI power is off", "off-bus probe failed for another reason")
    else:
        raise ValueError("device answered with power removed")
    return start


def restore(model, start):
    while (remaining := OFF_NS - (time.monotonic_ns() - start)) > 0:
        time.sleep(remaining / 1e9)
    elapsed = time.monotonic_ns() - start
    model.power_on()
    status = model.transfer([0x05, 0])[1]
    identity = jedec(model)
    require(status == 0 and identity == "EF 40 15", "power-on status or JEDEC differs")
    return dict(off_ns=elapsed, off_transfer_refused=True, power_on_status=status, power_on_jedec=identity)


def inject_write(source, bank, witness, fault, cut_address):
    # The writer uses the same CLI argument validation, driver and error exit as chip.spi.
    # The file lock also covers the off interval, until the interrupted driver has unwound.
    evidence = dict(programs=[], page_reads=[])
    with spi.file_chip(bank, True) as model:
        wire = FaultTransfer(model.transfer, fault)
        off_since = None

        def transfer(request):
            nonlocal off_since
            answer = wire(request)
            op = request[0]
            if op == 0x9f:
                evidence["jedec"] = bytes(answer[1:]).hex(" ").upper()
            elif op == 0x02:
                evidence["programs"].append(wire.last_program)
            elif op == 0x03 and len(request) == PAGE + 4:
                evidence["page_reads"].append(int.from_bytes(request[1:4], "big"))
            elif op == 0x05 and cut_address is not None and wire.last_program == cut_address and answer[1] & 1:
                evidence.update(cut_address=cut_address, status_at_cut=answer[1])
                off_since = disconnect(model)
                raise OSError("simulated supply cut during Page Program")
            return answer

        @contextmanager
        def adapter(path, writing):
            require(path == bank and writing, "unexpected injected device")
            yield transfer

        try:
            spi.main(["write", str(source), "--file-bank", str(bank)], file_adapter=adapter)
        finally:
            if off_since is not None:
                evidence.update(restore(model, off_since))
            save(witness, evidence)


def fresh_bank(folder, name):
    bank = folder/(name + ".spi")
    # check-blank itself is read-only, just as it is on the dedicated physical chip.
    with bank.open("xb") as stream:
        stream.write(b"\xff" * CAPACITY)
    return bank


def reader(kind, path, *, detached=False, trace=False):
    if kind == "EXO1":
        return command(BUILD/"exo-robot", path, *(["--trace"] if trace else []))
    args = ["--sidecar", SIDECAR, "--manifest", MANIFEST] if detached else []
    return module("engram", "packet-verify", path, *args)


def compare(a, b, expected):
    result = command("cmp", a, b)
    require(result.returncode == expected, f"cmp {a} {b}: got {result.returncode}, wanted {expected}")
    return result.returncode


def entry(name, target, image, identity, off_ns, expected_valid, check, out):
    result = outcome(check)
    if expected_valid:
        succeeded(check)
    else:
        require(check.returncode != 0 and not check.stdout and check.stderr, f"{name}: invalid rejection")
    raw = image.read_bytes()
    require(len(raw) == CAPACITY, f"{name}: wrong cold image length")
    pin = digest(raw)
    rel = f"images/{pin}.nor"
    atomic_write(out/rel, raw)
    return dict(scenario=name, target_sha256=digest(target.read_bytes()), image_sha256=pin,
                image_file=rel, jedec=identity, off_ns=off_ns,
                cmp_exit=compare(target, image, 0 if expected_valid else 1), reader=result,
                commit_page_erased=(raw[:PAGE] == ERASED))


def verify_members(check):
    info = json.loads(succeeded(check).stdout)
    manifest = json.loads(MANIFEST.read_bytes())
    require(info["layout"] == "ASB0" and info["packet_count"] == 4 and info["verified"],
            "unexpected ASB0 readout")
    for key, path in (("waveform_sha256", PACKETS/"input/waveform.exo"), ("packets_sha256", SIDECAR)):
        require(info[key] == manifest[key] == digest(path.read_bytes()), f"{key} differs from independent input")
    return info


def normal_and_damage(kind, source, target, folder, out):
    bank = fresh_bank(folder, kind)
    pre = verify_members(reader(kind, target, detached=True)) if kind == "ASB0" else None
    preflight = succeeded(file_spi("check-blank", None, bank))
    written = succeeded(file_spi("write", source, bank))
    # The writing host has exited. The power controller owns the file exclusively,
    # disconnects the simulated bus and supply, then a distinct process reads it.
    with spi.file_chip(bank, True) as model:
        identity = jedec(model)
        before = model.transfer([0x05, 0])[1]
        require(before == 0, "normal shutdown was not idle and write-disabled")
        power = restore(model, disconnect(model))
    image = folder/(kind + "-read.nor")
    succeeded(file_spi("read", image, bank))
    check = reader(kind, image, detached=True)
    good = entry(kind+"-normal", target, image, identity, power["off_ns"], True, check, out)
    good.update(power=power, status_before_cut=before, blank_exit=preflight.returncode, write=outcome(written))
    if kind == "ASB0":
        good.update(before_packet_verify=pre, after_packet_verify=verify_members(check))
        require(pre == good["after_packet_verify"], "packet verification changed after cold read")

    damaged = bytearray(image.read_bytes())
    address = 64 if kind == "EXO1" else damaged.index(b'"trial_id":"1"') + len(b'"trial_id":"')
    damaged[address] ^= 1
    copy = folder/(kind+"-damaged.nor")
    copy.write_bytes(damaged)
    check = reader(kind, copy, trace=True)
    bad = entry(kind+"-bitflip", target, copy, identity, power["off_ns"], False, check, out)
    if kind == "ASB0":
        require(check.returncode == 2, "unexpected packet-verify rejection")
    require(compare(target, image, 0) == 0 and bank.read_bytes() == image.read_bytes(), "source was damaged")
    bad.update(flip_offset=address, xor_mask=1, off_inherited_from=good["scenario"])
    return [good, bad]


def interrupted_or_fault(kind, source, target, folder, out, fault=None):
    label = fault or kind+"-mid-program"
    bank = fresh_bank(folder, label)
    raw = target.read_bytes()
    pages = [i for i in range(PAGE, CAPACITY, PAGE) if raw[i:i+PAGE] != ERASED]
    arg = ["--fault", fault] if fault else ["--cut-address", pages[len(pages)//2]]
    if fault == "occupied":
        with bank.open("r+b") as stream:
            stream.seek(CAPACITY-1)
            stream.write(b"\0")
        preflight = file_spi("check-blank", None, bank)
        require(preflight.returncode == 2 and not preflight.stdout and b"occupied" in preflight.stderr,
                "occupied test chip passed blank check")
    else:
        preflight = succeeded(file_spi("check-blank", None, bank))
    evidence = folder/(label + "-writer.json")
    write = module("tools.simulated_nor_bench", "inject-write", source, bank, evidence, *arg)
    message = FAULTS[fault] if fault else "simulated supply cut"
    require(write.returncode == 2 and not write.stdout and message in write.stderr.decode(),
            f"{label}: writer did not reject as specified: {write.stderr!r}")
    proof = json.loads(evidence.read_bytes())
    identity = proof["jedec"]
    require(identity == ("EF 40 14" if fault == "wrong_jedec" else "EF 40 15"), "wrong observed JEDEC")
    image = folder/(label+".nor")
    succeeded(file_spi("read", image, bank))
    valid = fault == "final_compare"
    check = reader(kind, image, detached=True, trace=not valid)
    row = entry(label, target, image, identity, proof.get("off_ns", 0), valid, check, out)
    row.update(write=outcome(write), blank_exit=preflight.returncode,
               programmed_pages=len(proof["programs"]), commit_command_sent=(0 in proof["programs"]))
    require(row["commit_page_erased"] != valid and row["commit_command_sent"] == valid,
            f"{label}: unexpected commit state")
    if not fault:
        idx = len(pages)//2
        cut = pages[idx]
        end = cut + PAGE//2
        require(proof["programs"] == pages[:idx+1] and proof["page_reads"] == pages[:idx],
                "did not interrupt the middle body page after verifying earlier pages")
        expected = ERASED + raw[PAGE:end] + b"\xff"*(CAPACITY-end)
        require(raw[cut:end] != ERASED[:PAGE//2] and raw[end:cut+PAGE] != ERASED[:PAGE//2]
                and image.read_bytes() == expected, "incorrect torn page or uncommitted body")
        require(proof["status_at_cut"] == 3 and proof["off_ns"] >= OFF_NS, "wrong supply cut state")
        row.update(cut_address=cut, bytes_completed_in_page=PAGE//2, earlier_pages_verified=idx,
                   status_at_cut=proof["status_at_cut"], power_on_status=proof["power_on_status"],
                   power_on_jedec=proof["power_on_jedec"], off_transfer_refused=proof["off_transfer_refused"])
    return row


def run(out):
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory(dir=out) as work:
        folder = Path(work)
        inputs = (("EXO1", BUILD/"demo.exo", BUILD/"demo.nor"),
                  ("ASB0", PACKETS/"archive.nor", PACKETS/"archive.nor"))
        for kind, source, target in inputs:
            rows.extend(normal_and_damage(kind, source, target, folder, out))
            rows.append(interrupted_or_fault(kind, source, target, folder, out))
        for fault in FAULTS:
            rows.append(interrupted_or_fault(*inputs[1], folder, out, fault))
    report = dict(device="W25Q16JV-IQ/JQ", capacity_bytes=CAPACITY, page_bytes=PAGE,
                  spi_mode=spi.SPI_MODE, nominal_spi_hz=spi.SPI_HZ, bus_cs="virtual 0.0",
                  passed=True, scenarios=rows)
    save(out/"results.json", report)
    print(f"{len(rows)} file-SPI scenarios passed: {out/'results.json'}")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="stage", required=True)
    bench = sub.add_parser("run")
    bench.add_argument("output", type=Path)
    inject = sub.add_parser("inject-write")
    for name in ("source", "bank", "witness"):
        inject.add_argument(name, type=Path)
    how = inject.add_mutually_exclusive_group(required=True)
    how.add_argument("--fault", choices=FAULTS)
    how.add_argument("--cut-address", type=int)
    args = cli.parse_args()
    if args.stage == "run":
        run(args.output)
    else:
        inject_write(args.source, args.bank, args.witness, args.fault, args.cut_address)
