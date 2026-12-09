from argparse import ArgumentParser
from contextlib import nullcontext
import json
from pathlib import Path
import sys

from .cartridge import CAPACITY, SOURCES, atomic_write, decode, encode, program_image
from .experiment import from_csv, measure, synthetic
from .packet_bank import verify_packets


def read_image(path):
    with path.open("rb") as handle:
        return handle.read(CAPACITY + 1)


def main():
    parser = ArgumentParser(description="ENGRAM//EXO   EEG cartridge laboratory")
    cmds = parser.add_subparsers(dest="cmd", required=True)
    cmds.add_parser("demo", help="generate deterministic synthetic EEG").add_argument("out", type=Path)
    ingest = cmds.add_parser("capture", help="read ordered CSV samples from a file or stdin")
    ingest.add_argument("input", help="filename or -")
    ingest.add_argument("out", type=Path)
    ingest.add_argument("--rate", type=int, required=True)
    ingest.add_argument("--label", required=True, help="ASCII recording/channel identifier")
    ingest.add_argument("--source", choices=SOURCES.values(), required=True)
    for name in ["inspect", "erp", "program"]:
        sub = cmds.add_parser(name)
        sub.add_argument("image", type=Path)
        if name == "program":
            sub.add_argument("out", type=Path, help="output file for a simulated NOR bank")
    verifier = cmds.add_parser("packet-verify", help="verify a NOR archive or an EXO1 plus its sidecar and manifest")
    verifier.add_argument("image", type=Path)
    verifier.add_argument("--sidecar", type=Path, help="ASEND JSON Lines ledger")
    verifier.add_argument("--manifest", type=Path, help="JSON manifest for the ledger and waveform")
    args = parser.parse_args()
    try:
        if args.cmd == "demo":
            atomic_write(args.out, encode(synthetic()))
        elif args.cmd == "packet-verify":
            image = read_image(args.image)
            if args.image.suffix.lower() == ".nor" and len(image) != CAPACITY:
                raise ValueError("expected a complete 2 MiB .nor image")
            result = verify_packets(image,
                                    sidecar=args.sidecar.read_bytes() if args.sidecar else None,
                                    manifest=args.manifest.read_bytes() if args.manifest else None)
            print(json.dumps(result, indent=2))
        elif args.cmd == "capture":
            source = 0 if args.source == "synthetic" else 1
            stream = nullcontext(sys.stdin) if args.input == "-" else open(args.input, newline="", encoding="utf-8")
            with stream as handle:
                record = from_csv(handle, args.rate, args.label, source)
            atomic_write(args.out, encode(record))
        else:
            data = read_image(args.image)
            rec = decode(data)
            result = {"source": SOURCES[rec.source], "label": rec.label, "rate_hz": rec.rate,
                      "samples": len(rec.samples), "events": len(rec.events)}
            if args.cmd == "erp":
                result.update(measure(rec))
            if args.cmd == "program":
                if args.out.resolve() == args.image.resolve():
                    raise ValueError("use a separate output file for the bank")
                atomic_write(args.out, program_image(data))
                result["simulated_nor_bytes"] = CAPACITY
            print(json.dumps(result, indent=2))
    except (ValueError, OSError, OverflowError) as exc:
        parser.exit(2, f"engram: {exc}\n")


if __name__ == "__main__":
    main()
