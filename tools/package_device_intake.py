"""Package the static four-cue sender and its NumPy-only reader for an acquisition partner."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from engram.cartridge import atomic_write


ROOT = Path(__file__).resolve().parents[1]
FILES = ("LICENSE", "source_memory/__init__.py", "source_memory/paired_format.py",
         "source_memory/ui/paired-send.html", "source_memory/ui/paired-send.js",
         "source_memory/ui/style.css", "source_memory/ui/paired-send.css",
         "tools/known_direction_intake.py")


def pack(output):
    files = {name: (ROOT/name).read_bytes() for name in FILES}
    files["README.md"] = (ROOT/"docs/KNOWN_DIRECTION_DEVICE_INTAKE.md").read_bytes()
    files["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                  for name,data in sorted(files.items())).encode()
    stream = BytesIO()
    with ZipFile(stream, "w") as bundle:
        for name, data in sorted(files.items()):
            info = ZipInfo("engram-exo-device-intake/" + name)
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data, compress_type=ZIP_DEFLATED)
    atomic_write(output, stream.getvalue())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    pack(parser.parse_args().output)
