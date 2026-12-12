import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.sam_handoff_score import DOC, IMAGES, LABELS, evaluate, open_seal, score

PIN = 'a2dbe5c80dee59129321c849893e62384cd0f98b255ed6876ad8891219d19208'


class SamHandoffTest(unittest.TestCase):
    def test_registered_score(self):
        self.assertEqual(score(DOC, IMAGES, PIN), json.loads((DOC/'score.json').read_bytes()))

    def test_tampering_prevents_scoring(self):
        with self.assertRaisesRegex(ValueError, 'receipt changed'):
            open_seal(DOC, IMAGES, '0'*64)
        with TemporaryDirectory() as tmp:
            for changed in ('world.json', 'decisions.jsonl'):
                for name in ('world.json', 'decisions.jsonl'):
                    (Path(tmp)/name).write_bytes((DOC/name).read_bytes() + (b' ' if name == changed else b''))
                with self.assertRaisesRegex(ValueError, 'reference or decisions'):
                    open_seal(Path(tmp), IMAGES, PIN)

    def test_partial_or_wrong_answers_fail(self):
        w, answers, storage, flips = open_seal(DOC, IMAGES, PIN)
        for failure in ('wrong day', 'no return', 'nonminimal', 'wrong swap', 'partial', 'blank'):
            with self.subTest(failure=failure):
                altered = copy.deepcopy(answers)
                own = altered['i0', 'own'][0]
                if failure == 'wrong day':
                    own['evidence'][1]['day'] += 1
                if failure == 'no return':
                    own['legs'].pop()
                if failure == 'nonminimal':
                    path = own['legs'][1]
                    path[:0] = path[:2]
                if failure == 'wrong swap':
                    altered['i0', 'swap'] = altered['i0', 'own']
                if failure == 'partial':
                    row = next(r for r in altered['i0', 'masked'] if not r['legs'])
                    row['legs'] = own['legs'][:1]
                if failure == 'blank':
                    altered['i0', 'empty'][0] = own
                self.assertFalse(evaluate(LABELS[:2], w, altered, storage, flips)['passed'])
