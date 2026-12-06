import argparse
import json
from pathlib import Path
from contextlib import nullcontext
import sys

from engram.cartridge import CAPACITY, atomic_write, decode
from . import pipeline


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    atomic_write(path, (json.dumps(data, ensure_ascii=False, allow_nan=False) + "\n").encode())


def main():
    cli = argparse.ArgumentParser(description="ENGRAM//EXO source-memory bench")
    subs = cli.add_subparsers(dest="action", required=True)
    for action, args in {"epochs": ["record", "manifest", "edges", "out"],
                         "fit": ["epochs", "key", "out"], "predict": ["model", "epochs", "out"],
                         "score": ["predictions", "key", "out"], "demo": ["directory"]}.items():
        sub = subs.add_parser(action)
        for name in args:
            sub.add_argument(name, type=Path)
    ingest = subs.add_parser("ingest", help="read sample,uv,optical from one device clock")
    ingest.add_argument("manifest", type=Path)
    ingest.add_argument("stream", help="CSV filename or -")
    ingest.add_argument("directory", type=Path)
    ingest.add_argument("--rate", type=int, required=True)
    a = cli.parse_args()
    try:
        if a.action == "ingest":
            from .acquisition import bundle
            source = nullcontext(sys.stdin) if a.stream == "-" else open(a.stream, newline="")
            with source as stream:
                print(json.dumps(bundle(stream, read(a.manifest), a.rate, a.directory)))
            return
        if a.action == "demo":
            from .fixture import demo
            print(json.dumps(demo(a.directory), indent=2))
            return
        if any(p.resolve() == a.out.resolve() for k,p in vars(a).items() if k not in ("action","out")):
            raise ValueError("output must differ from input files")
        if a.action == "epochs":
            with a.record.open("rb") as data, a.edges.open(newline="") as edges:
                result = pipeline.make_epochs(decode(data.read(CAPACITY+1)), read(a.manifest), edges)
        elif a.action == "fit":
            result = pipeline.fit(read(a.epochs), read(a.key))
        elif a.action == "predict":
            result = pipeline.predict(read(a.model), read(a.epochs))
        else:
            result = pipeline.score(read(a.predictions), read(a.key))
        save(a.out, result)
    except (ValueError, OSError, TypeError, KeyError) as error:
        cli.exit(2, f"source-memory: {error}\n")


if __name__ == "__main__":
    main()
