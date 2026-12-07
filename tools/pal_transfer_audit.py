"""Compare newly extracted pre-write payloads with the existing second-session NOR images."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import json
from pathlib import Path

import numpy as np

from tools import pal_dyad as dyad
from tools import pal_expanded as expanded
from tools import pal_report as pal
from tools.wave_archive import read_nor


def check_person(cache, directory, person, entry, trials):
    original = expanded.extract_payloads(cache, person, dyad.SOURCES, require_recording=True, session=1)
    total_bytes = 0
    mismatches = 0
    for mode, before in original.items():
        path = directory / f"{person}-{mode}.nor"
        if pal.common.fingerprint(path) != entry[mode]:
            raise ValueError(f"Archived image changed for {person}, {mode}")
        after = read_nor(path.read_bytes())
        if after != before:
            raise ValueError(f"Readback differs from new pre-write payload for {person}, {mode}")
        total_bytes += len(before)
        if mode == "voice":
            with np.load(io.BytesIO(before), allow_pickle=False) as pre, np.load(io.BytesIO(after), allow_pickle=False) as post:
                index = {int(n):i for i,n in enumerate(pre["lists"])}
                first = pal.similarities(pre["values"])
                second = pal.similarities(post["values"])
            if pal.decision_digest(first) != entry["voice_decisions"]:
                raise ValueError(f"Pre-write candidate ordering differs from previous experiment for {person}")
            for t in trials:
                i = index[t.number]
                left, right = first[i,t.query], second[i,t.query]
                if t.said != t.cue:
                    left, right = np.delete(left,t.cue), np.delete(right,t.cue)
                mismatches += int(not np.array_equal(left.max()-left<=1e-12, right.max()-right<=1e-12))
    return dict(images=len(original), payload_bytes=total_bytes, reports=len(trials),
                intrusions=sum(t.cue != t.said for t in trials), changed_first_choices=mismatches)


def run(cache, directory, workers):
    if workers < 1:
        raise ValueError("At least one worker is required")
    records, design = dyad.enroll(cache)
    if dyad.digest(design) != dyad.digest(json.loads(dyad.DESIGN.read_text())):
        raise ValueError("Behavioral records changed")
    ledger = json.loads(dyad.BANKS.read_text())
    def check(person):
        return person, check_person(cache, directory, person, ledger[person], records[person])
    with ThreadPoolExecutor(workers) as pool:
        details = dict(pool.map(check, ledger))
    totals = {k:sum(v[k] for v in details.values()) for k in next(iter(details.values()))}
    return dict(participants=details, totals=totals, ledger_sha256=hashlib.sha256(dyad.BANKS.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache", type=Path)
    parser.add_argument("banks", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(run(args.cache, args.banks, args.workers), indent=2, sort_keys=True))
