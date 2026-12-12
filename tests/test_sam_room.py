import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.sam_room_score import ROOT, score

DOC = ROOT/'docs/sam-room'
LOG = ROOT/'site/robot/room/log'


class SamRoomTest(unittest.TestCase):
    def test_scored_world(self):
        expected = json.loads((DOC/'score.json').read_bytes())
        self.assertTrue(expected['passed'])
        self.assertEqual(score(DOC,LOG,expected['receipt_sha256']),expected)

    def test_changed_reference_or_prediction(self):
        pin = json.loads((DOC/'score.json').read_bytes())['receipt_sha256']
        with TemporaryDirectory() as tmp:
            for name in ('world.json','decisions.jsonl'):
                for part in ('world.json','decisions.jsonl'):
                    (Path(tmp)/part).write_bytes((DOC/part).read_bytes()+(b' ' if name==part else b''))
                with self.assertRaisesRegex(ValueError,'reference or decisions'):
                    score(Path(tmp),LOG,pin)
        with self.assertRaisesRegex(ValueError,'receipt changed'):
            score(DOC,LOG,'0'*64)
