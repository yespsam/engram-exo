import hashlib
import json
from collections import Counter
from pathlib import Path
import unittest

from engram.active_packet import decode_sidecar
from engram.packet_bank import session_manifest


class PublishedReplayTests(unittest.TestCase):
    def test_public_sidecars_match_week_two_digests_and_manifests(self):
        docs = Path(__file__).resolve().parents[1] / "docs"
        report = json.loads((docs / "paired-packet-replay.json").read_bytes())
        directory = docs / "paired-packet-replay"
        digests = report["packets_sha256"]
        self.assertEqual(set(digests), {f"P{i:02d}" for i in range(2, 19)})
        statuses, hashes = Counter(), []
        for person, expected in sorted(digests.items()):
            ledger = directory / (person + ".asend.jsonl")
            manifest = directory / (person + ".manifest.json")
            raw = ledger.read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), expected)
            meta = session_manifest(raw, report["created_at"])
            self.assertEqual(json.loads(manifest.read_bytes()), meta)
            self.assertEqual((meta["subject_id"], meta["session_id"]), (person, "recording-regression-" + person))
            rows = decode_sidecar(raw)
            self.assertEqual([p["trial_id"] for p in rows], [str(i) for i in range(49, 61)])
            statuses.update(p["delivery_status"] for p in rows)
            for f in (ledger, manifest):
                hashes.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}")
        self.assertEqual((directory / "SHA256SUMS").read_text().splitlines(), hashes)
        self.assertEqual(statuses, report["packet_status"])
        self.assertEqual(sum(statuses.values()), report["matched_agreement_decisions"])
