"""Check the public evidence and admission rules without starting another SPI run."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.sam_store import ROOT, active, manifest, publish, repair
from tools.sam_storage_score import score
from tools.simulated_nor_bench import digest, save


class SamStorageTests(unittest.TestCase):
    def setUp(self):
        self.public = ROOT/'site/robot/sam'
        self.data = (self.public/'runs.jsonl').read_bytes()

    def test_evidence(self):
        result = score(self.data)
        self.assertEqual(result,json.loads((self.public/'score.json').read_bytes()))
        self.assertTrue(result['passed'])
        self.assertEqual(result['outages'],108)
        self.assertEqual(result['random_distinct'],100)
        self.assertEqual(result['random_exact'],100)
        self.assertEqual(result['recoveries'],4)
        self.assertEqual(result['refused'],7)

    def test_early_release_despite_whole_image_match(self):
        rows = list(map(json.loads,self.data.splitlines()))
        self.assertEqual(rows[101]['cmp'],[0,0])
        self.assertEqual(rows[101]['version'],1)
        rows[101]['robot'] = rows[103]['robot']
        bad = score(b'\n'.join(json.dumps(r).encode() for r in rows))
        self.assertFalse(bad['passed'])
        self.assertEqual(bad['unexpected_pending_outputs'],1)

    def test_drop_or_duplicate(self):
        rows = self.data.splitlines()
        for bad in (rows[:-1],rows[:1]+rows[:-1]):
            with self.assertRaisesRegex(ValueError,'missing, duplicate'):
                score(b'\n'.join(bad))

    def test_short_outage_modified_cut_and_invalid_output(self):
        rows = list(map(json.loads,self.data.splitlines()))
        rows[0]['power'][1]['off_ns'] = 4_999_999_999
        rows[1]['cold'][1] = '0'*64
        rows[-1]['rejected']['stdout_bytes'] = 1
        result = score(b'\n'.join(json.dumps(r).encode() for r in rows))
        for key in ('outage','cut_bytes','manifest'):
            self.assertFalse(result['checks'][key])
        self.assertFalse(result['passed'])
        self.assertEqual(result['damaged_outputs'],1)

    def test_stale_generation_and_no_implicit_reinitialization(self):
        with TemporaryDirectory() as tmp:
            host = Path(tmp)
            save(host/'current.json',manifest(1))
            save(host/'head.json',dict(version=2,sha256=digest((host/'current.json').read_bytes())))
            with self.assertRaisesRegex(ValueError,'checkpoint'):
                active(host)
            with self.assertRaisesRegex(ValueError,'initialized'):
                publish(host,[b''])
            with self.assertRaisesRegex(ValueError,'checkpoint'):
                repair(host,[host/'a',host/'b'],host)
            self.assertFalse((host/'replacement.spi').exists())
