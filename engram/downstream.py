"""Read a cold ASB0 archive and emit verified receiver decisions."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

from .active_packet import decode_sidecar
from .cartridge import atomic_write
from .packet_bank import FILES, read_archive


def consume(directory):
    image = (directory / "archive.nor").read_bytes()
    _, ledger, manifest = read_archive(image)
    if (directory / FILES[1]).read_bytes() != ledger:
        raise ValueError("detached packet ledger differs from the bank")
    if (directory / FILES[2]).read_bytes() != manifest:
        raise ValueError("detached manifest differs from the bank")

    counts = dict(actions=0, retry_requests=0, missing=0)
    other = dict(eog_control=0, prestim_control=0, report_button=0)
    events = []
    for packet in decode_sidecar(ledger):
        source = packet["source"]
        if source not in ("active_send_eeg", "synthetic_fixture"):
            other[source] += 1
            continue
        event = {name: packet[name] for name in
                 ("subject_id", "session_id", "trial_id", "source", "delivery_status")}
        status = event["delivery_status"]
        if status == "delivered":
            event["action"] = packet["intent_label"]
            counts["actions"] += 1
        elif status == "retry":
            counts["retry_requests"] += 1
        else:  # The ASEND decoder has already validated the three statuses.
            counts["missing"] += 1
        events.append(event)
    return dict(schema="asend.downstream.v1", archive_sha256=hashlib.sha256(image).hexdigest(),
                main_counts=counts, other_source_packets=other, events=events)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path, help="cold archive directory containing the bank, ledger and manifest")
    cli.add_argument("--output", type=Path, help="also write the verified JSON outside the input directory")
    args = cli.parse_args()
    try:
        if args.output:
            archive = args.directory.resolve()
            if args.output.parent.resolve().is_relative_to(archive) or args.output.resolve().is_relative_to(archive):
                raise ValueError("choose an output outside the read-only archive directory")
        report = consume(args.directory)
        data = (json.dumps(report, indent=2) + "\n").encode()
        if args.output:
            atomic_write(args.output, data)
        sys.stdout.buffer.write(data)
    except (ValueError, OSError) as exc:
        cli.exit(2, f"downstream: {exc}\n")


if __name__ == "__main__":
    main()
