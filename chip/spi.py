"""Bench-only adapter for a dedicated W25Q16JV-IQ SPI NOR cartridge."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import time

from engram.cartridge import CAPACITY, PAGE, NorBank, atomic_write, program_image
from engram.packet_bank import MAGIC, read_archive

JEDEC_ID = bytes.fromhex("ef4015")
SPI_MODE = 0
SPI_HZ = 1_000_000


class SpiBank:
    def __init__(self, transfer):
        self.transfer = transfer
        self.wait_idle()
        if bytes(transfer([0x9f, 0, 0, 0])[1:]) != JEDEC_ID:
            raise ValueError("unexpected JEDEC ID; expected EF 40 15")

    def status(self):
        response = self.transfer([0x05, 0])
        if len(response) != 2:
            raise OSError("incomplete NOR status transfer")
        return response[1]

    def wait_idle(self):
        deadline = time.monotonic() + 2
        while self.status() & 1:
            if time.monotonic() >= deadline:
                raise TimeoutError("NOR busy timeout")
            time.sleep(.001)

    @staticmethod
    def command(opcode, address):
        return [opcode, *address.to_bytes(3, "big")]

    def read(self, address, length):
        response = self.transfer(self.command(0x03, address) + [0]*length)
        if len(response) != 4 + length:
            raise OSError(f"incomplete NOR read at {address}")
        return bytes(response[4:])

    def snapshot(self):
        # 2 KiB transfers also fit a common 4096-byte spidev transfer limit.
        return b"".join(self.read(i, 2048) for i in range(0, CAPACITY, 2048))

    def check_blank(self):
        image = self.snapshot()
        blank = b"\xff" * PAGE
        for address in range(0, CAPACITY, PAGE):
            if image[address:address + PAGE] != blank:
                raise ValueError(f"occupied page at {address}; use an erased, dedicated chip")

    def write_cartridge(self, image):
        if image.startswith(MAGIC):
            read_archive(image)
            target = image
        else:
            target = program_image(image)
        current = self.snapshot()
        pending = []
        blank = b"\xff" * PAGE
        # Write the header page last. A new cartridge becomes visible only after its body.
        for address in (*range(PAGE, CAPACITY, PAGE), 0):
            old, new = current[address:address+PAGE], target[address:address+PAGE]
            if old == new:
                continue
            if old != blank:
                raise ValueError(f"occupied page at {address}; use an erased, dedicated chip")
            pending.append((address, new))
        if pending and current[:PAGE] != blank:
            raise ValueError("occupied commit page on an incomplete bank; use an erased, dedicated chip")
        for address, page in pending:
            self.transfer([0x06])
            if not self.status() & 2:
                raise OSError("write-enable latch is clear")
            self.transfer(self.command(0x02, address) + list(page))
            self.wait_idle()
            if self.read(address, PAGE) != page:
                raise OSError(f"page readback failed at {address}")
        if self.snapshot() != target:
            raise OSError("bank readback failed")
        return len(pending)


class FileSpi:
    """File-backed array with volatile power, WEL and pending Page Program state."""
    def __init__(self, stream, *, mode=SPI_MODE):
        if mode != 0:
            raise ValueError("file SPI bench requires mode 0")
        self.stream = stream
        self.powered = False
        self.power_on()

    def power_on(self):
        if self.powered:
            return
        self.stream.seek(0)
        snapshot = self.stream.read(CAPACITY + 1)
        if len(snapshot) != CAPACITY:
            raise ValueError("file bank must be exactly 2 MiB")
        # Validates the next page's NOR transitions. Only the file is persistent.
        self._target = NorBank()
        self._target.data[:] = snapshot
        self.pending = None
        self.enabled = False
        self.powered = True

    def power_off(self):
        self.stream.flush()
        self.powered = False
        self.pending = None
        self.enabled = False
        self._target = None

    def _poll_program(self):
        # Two simulated program steps. Return BUSY until the whole payload is durable
        # in the modeled array. Neither power loss nor closing a handle finishes it.
        address, page, written = self.pending
        if written is None:
            end = len(page) // 2
            self.stream.seek(address)
            self.stream.write(page[:end])
            self.pending = (address, page, end)
            return 3  # BUSY | WEL
        self.stream.seek(address + written)
        self.stream.write(page[written:])
        self.pending = None
        self.enabled = False
        return 0

    def transfer(self, request):
        if not self.powered:
            raise OSError("file SPI power is off")
        op = request[0]
        if op == 0x05:
            status = self._poll_program() if self.pending is not None else int(self.enabled) << 1
            return [0, status]
        if self.pending is not None:
            raise OSError("file SPI page program is busy")
        if op == 0x9f:
            return [0, *JEDEC_ID]
        if op == 0x06:
            self.enabled = True
            return [0]
        address = int.from_bytes(request[1:4], "big")
        if op == 0x03:
            self.stream.seek(address)
            return [0] * 4 + list(self.stream.read(len(request) - 4))
        if op == 0x02 and self.enabled:
            page = bytes(request[4:])
            self._target.program(address, page)
            self.pending = (address, page, None)
            return [0] * len(request)
        raise ValueError("unsupported command or page program without write enable")


@contextmanager
def file_chip(path, writing):
    import fcntl  # POSIX file-backed bench; physical spidev uses its own adapter.
    fresh = False
    if writing:
        try:
            handle = path.open("x+b")
            fresh = True
        except FileExistsError:
            handle = path.open("r+b")
    else:
        handle = path.open("rb")
    with handle as stream:
        fcntl.flock(stream, fcntl.LOCK_EX if writing else fcntl.LOCK_SH)
        if fresh:
            stream.write(bytes([255]) * CAPACITY)
        try:
            yield FileSpi(stream)
        finally:
            if writing:
                stream.flush()
                os.fsync(stream.fileno())


@contextmanager
def file_device(path, writing):
    with file_chip(path, writing) as model:
        yield model.transfer


@contextmanager
def hardware_device(bus, cs):
    import spidev
    device = spidev.SpiDev()
    try:
        device.open(bus, cs)
        device.mode = SPI_MODE
        device.max_speed_hz = SPI_HZ
        yield device.xfer2
    finally:
        device.close()


def main(argv=None, *, file_adapter=file_device):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["write", "read", "check-blank"],
                        help="check-blank requires every byte to be 0xFF; a chip already holding "
                             "the same programmed image is reported as occupied")
    parser.add_argument("path", type=Path, nargs="?", help="input for write, output for read")
    parser.add_argument("--bus", type=int)
    parser.add_argument("--cs", type=int)
    parser.add_argument("--file-bank", type=Path, help="simulate the SPI device with a dedicated 2 MiB file")
    args = parser.parse_args(argv)
    if (args.path is None) != (args.action == "check-blank"):
        parser.error("write/read require a path; check-blank takes no output path")
    if args.file_bank is None:
        if args.bus is None or args.cs is None:
            parser.error("specify --file-bank or both --bus and --cs")
        adapter = hardware_device(args.bus, args.cs)
    else:
        same_path = args.path is not None and args.file_bank.resolve() == args.path.resolve()
        if args.bus is not None or args.cs is not None or same_path:
            parser.error("file bank must be distinct from input/output and exclusive of --bus/--cs")
        adapter = file_adapter(args.file_bank, args.action == "write")
    try:
        image = args.path.read_bytes() if args.action == "write" else None
        with adapter as transfer:
            flash = SpiBank(transfer)
            if args.action == "check-blank":
                flash.check_blank()
                print(f"Verified all {CAPACITY} bytes erased (0xFF).")
            elif args.action == "read":
                atomic_write(args.path, flash.snapshot())
            else:
                count = flash.write_cartridge(image)
                print(f"Verified whole bank; programmed {count} pages.")
    except ImportError:
        parser.exit(2, "Physical Linux adapter requires spidev.\n")
    except (OSError, ValueError) as exc:
        parser.exit(2, f"spi: {exc}\n")


if __name__ == "__main__":
    main()
