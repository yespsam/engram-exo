"""Build, check and print Git commit messages for raw-byte SHA-256 research locks."""
import argparse
import hashlib
import json
import re
from pathlib import Path


def file_digest(path):
    sha = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):
            sha.update(block)
    return sha.hexdigest()


def verified_json(path,expected):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=expected:
        raise ValueError(f"SHA-256 mismatch for {path}")
    return json.loads(raw)


def assignments(items):
    result = {}
    for arg in items:
        name,sep,source = arg.partition("=")
        if not sep or not re.fullmatch(r"[A-Za-z0-9_./-]+",name) or not source or name in result:
            raise ValueError(f"Invalid or duplicate file role: {arg}")
        result[name] = source
    return result


def create(files,inherited=()):
    values = {k:file_digest(path) for k,path in assignments(files).items()}
    for name,ref in assignments(inherited).items():
        path,sep,field = ref.rpartition("#")
        if not sep or name in values:
            raise ValueError(f"Invalid inherited role: {name}")
        # Reference the earlier public digest without reading the held answer bytes.
        value = json.loads(Path(path).read_bytes())[field]
        if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):
            raise ValueError(f"Invalid prior SHA-256 for {name}")
        values[name] = value
    if not values:
        raise ValueError("No file hashes supplied")
    return {"algorithm":"sha256","files":dict(sorted(values.items()))}


def check(lock,files):
    if lock!=create(files):
        raise ValueError("Locked file hashes or role roster differ")


def message(title,path):
    lock = json.loads(Path(path).read_bytes())
    if lock["algorithm"]!="sha256" or not lock["files"]:
        raise ValueError("Invalid file lock")
    return "\n".join([title,"",f"Lock-file-SHA256: {file_digest(path)}",
                      *(f"SHA256-{name}: {value}" for name,value in sorted(lock["files"].items()))])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="stage",required=True)
    write = sub.add_parser("write")
    write.add_argument("--file",action="append",default=[],metavar="ROLE=PATH")
    write.add_argument("--from-lock",action="append",default=[],metavar="ROLE=PRIOR_JSON#FIELD")
    verify = sub.add_parser("verify")
    verify.add_argument("lock",type=Path)
    verify.add_argument("--file",action="append",required=True,metavar="ROLE=PATH")
    msg = sub.add_parser("message")
    msg.add_argument("title")
    msg.add_argument("lock",type=Path)
    a = parser.parse_args()
    if a.stage=="write":
        print(json.dumps(create(a.file,a.from_lock),indent=2,sort_keys=True))
    elif a.stage=="verify":
        check(json.loads(a.lock.read_bytes()),a.file)
        print("All locked file hashes verified")
    else:
        print(message(a.title,a.lock))
