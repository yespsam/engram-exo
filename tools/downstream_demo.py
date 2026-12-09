"""Run the standalone downstream reader on the two recovered synthetic archives."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import UUID

from engram.cartridge import atomic_write


def reader(directory, *args):
    return subprocess.run([sys.executable, "-m", "engram.downstream", str(directory), *map(str, args)],
                          capture_output=True)


def check_damage(directory):
    with TemporaryDirectory() as tmp:
        damaged = Path(tmp) / "archive"
        damaged.mkdir()
        ledger = (directory / "packets.asend.jsonl").read_bytes()
        (damaged / "packets.asend.jsonl").write_bytes(ledger)
        (damaged / "archive.manifest.json").write_bytes((directory / "archive.manifest.json").read_bytes())
        image = bytearray((directory / "archive.nor").read_bytes())
        # Flip a seconds digit in the last packet. Its timestamp remains valid ASEND.
        field = b'"timestamp_utc":"'
        offset = image.rindex(ledger) + ledger.rindex(field) + len(field) + 18
        image[offset] ^= 1
        (damaged / "archive.nor").write_bytes(image)
        output = Path(tmp) / "actions.json"
        result = reader(damaged, "--output", output)
        if (result.returncode != 2 or result.stdout or output.exists()
                or b"checksum differs" not in result.stderr):
            raise ValueError("damaged archive did not fail integrity verification before output")
        return dict(byte_offset=offset, xor_mask=1, exit_code=result.returncode,
                    stdout_bytes=len(result.stdout), result_created=output.exists())


def check_session(archive_report, session_id, counts):
    # Only the harness uses the upstream report to locate the recovered directory.
    directory = archive_report.parent / json.loads(archive_report.read_bytes())["archive_directory"]
    result = reader(directory)
    if result.returncode:
        raise ValueError(result.stderr.decode().strip())
    report = json.loads(result.stdout)
    events = report["events"]
    if (report["main_counts"] != counts or len(events) != 12
            or any(row["session_id"] != session_id or row["source"] != "synthetic_fixture" for row in events)):
        raise ValueError(f"incorrect downstream counts or provenance for {session_id}")
    if counts["retry_requests"]:
        tenth = events[9]
        if (tenth["trial_id"] != str(UUID(int=58)) or tenth["delivery_status"] != "retry"
                or "action" in tenth):
            raise ValueError("the tenth trial must request a retry without an action")
    return dict(downstream=report, damage_check=check_damage(directory))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("retry_report", type=Path)
    cli.add_argument("frozen_report", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    retry = check_session(args.retry_report, str(UUID(int=941)), dict(actions=10, retry_requests=1, missing=1))
    frozen = check_session(args.frozen_report, str(UUID(int=940)), dict(actions=11, retry_requests=0, missing=1))
    report = {"schema": "asend.downstream-demo.v1", "03ad": retry, "03ac": frozen}
    atomic_write(args.output, (json.dumps(report, indent=2) + "\n").encode())


if __name__ == "__main__":
    main()
