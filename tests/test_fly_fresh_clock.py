import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.fly_fresh_clock import history_seeds, observe


class FreshClockTest(unittest.TestCase):
    def test_cold_reader_refuses_reference_fields_without_access_to_training(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            req = dict(token='request', archive='0'*64, seed=3, a_side=1, target=0)
            (base/'requests.jsonl').write_text(json.dumps(req)+'\n')
            with self.assertRaisesRegex(ValueError, 'Unexpected blind input'):
                observe(base, 'blind')
            self.assertFalse((base/'blind.jsonl').exists())

    def test_reused_source_seed_is_detected_even_with_complete_counts(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            for file,field,seeds in [('training','source_seed',range(32)),('requests','seed',range(31,63))]:
                (base/(file+'.jsonl')).write_text(''.join(json.dumps({field:s})+'\n' for s in seeds))
            with self.assertRaisesRegex(ValueError, 'distinct source and restart seeds'):
                history_seeds(base)
