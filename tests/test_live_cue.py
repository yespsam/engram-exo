import json
from pathlib import Path
import unittest

from tools.live_cue import ROUNDS, score

TRANSCRIPT = Path(__file__).resolve().parents[1] / "docs" / "live-cue-transcript.json"


class LiveCueTests(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(TRANSCRIPT.read_bytes())

    def test_rescore_public_transcript_checks_answer_order(self):
        row = next(r for r in self.record["live"]["rows"] if len(set(r["replies"][0])) == 2)
        baseline = score(self.record)
        row["replies"][0].reverse()
        result = score(self.record)
        self.assertEqual(result["original_hits"], baseline["original_hits"] - 1)
        self.assertEqual(result["replica_hits"], baseline["replica_hits"])
        self.assertLess(result["identical_replies"], ROUNDS)
        self.assertFalse(result["passed"])

    def test_rejects_early_question(self):
        times = self.record["live"]["rows"][0]["times_ns"]
        times[2] = times[1]
        with self.assertRaisesRegex(ValueError, "too early"):
            score(self.record)

    def test_rejects_tape_changed_after_warmup(self):
        self.record["replay"][0] ^= 1
        with self.assertRaisesRegex(ValueError, "sealed warmup"):
            score(self.record)
