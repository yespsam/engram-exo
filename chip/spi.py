"""Bench-only adapter for a dedicated W25Q16JV-IQ SPI NOR cartridge."""
import argparse
from pathlib import Path
import time

from engram.cartridge import CAPACITY, PAGE, atomic_write, program_image


class SpiBank:
    def __init__(self, transfer):
        self.transfer = transfer
        self.wait_idle()
        if bytes(transfer([0x9f, 0, 0, 0])[1:]) != bytes.fromhex("ef4015"):
            raise ValueError("unexpected JEDEC ID; expected EF 40 15")

    def status(self):
        return self.transfer([0x05, 0])[1]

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
        return bytes(self.transfer(self.command(0x03, address) + [0]*length)[4:])

    def snapshot(self):
        # 2 KiB transfers also fit a common 4096-byte spidev transfer limit.
        return b"".join(self.read(i, 2048) for i in range(0, CAPACITY, 2048))

    def write_cartridge(self, image):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["write", "read"])
    parser.add_argument("path", type=Path, help="EXO1 input for write, full NOR output for read")
    parser.add_argument("--bus", type=int, required=True)
    parser.add_argument("--cs", type=int, required=True)
    args = parser.parse_args()
    try:
        import spidev
    except ImportError:
        parser.exit(2, "Linux bench adapter requires the spidev package.\n")
    device = spidev.SpiDev()
    try:
        device.open(args.bus, args.cs)
        device.mode = 0
        device.max_speed_hz = 1000000
        flash = SpiBank(device.xfer2)
        if args.action == "read":
            atomic_write(args.path, flash.snapshot())
        else:
            count = flash.write_cartridge(args.path.read_bytes())
            print(f"Verified whole chip; programmed {count} pages.")
    finally:
        device.close()


if __name__ == "__main__":
    main()
