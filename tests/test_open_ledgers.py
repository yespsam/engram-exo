import json
import tempfile
import unittest
from pathlib import Path

from tools.fr_order_neural import DOCS
from tools.peers_recall_blind_score import score_files
from tools.research_lock import check, create, file_digest, message


class OpenLedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        original = DOCS/"open-ledgers/peers-46"
        self.ledger,self.key = self.root/"ledger.json",self.root/"answers.json"
        self.ledger.write_bytes((original/"ledger.json").read_bytes())
        self.key.write_bytes((original/"answers.json").read_bytes())
        self.pred = json.loads((DOCS/"peers-recall-blind-predictions.json").read_bytes())
        self.initial = json.loads((DOCS/"peers-recall-questions.json").read_bytes())

    def test_both_public_files_match_original_result(self):
        result = score_files(self.ledger,self.key,self.pred,self.initial)
        self.assertEqual(result,json.loads((DOCS/"peers-recall-blind-result.json").read_bytes()))

    def test_changed_ledger_rejected_before_opening_answers(self):
        self.ledger.write_bytes(self.ledger.read_bytes()+b"\n")
        self.key.unlink()
        with self.assertRaisesRegex(ValueError,"SHA-256 mismatch.*ledger"):
            score_files(self.ledger,self.key,self.pred,self.initial)

    def test_changed_key_rejected(self):
        key = json.loads(self.key.read_bytes())
        key[min(key)] ^= 1
        self.key.write_text(json.dumps(key))
        with self.assertRaisesRegex(ValueError,"SHA-256 mismatch.*answers"):
            score_files(self.ledger,self.key,self.pred,self.initial)

    def test_missing_question_even_with_valid_local_hash_is_rejected(self):
        rows = json.loads(self.ledger.read_bytes())[:-1]
        self.ledger.write_text(json.dumps(rows))
        with self.assertRaisesRegex(ValueError,"roster"):
            score_files(self.ledger,self.key,dict(self.pred,ledger_sha256=file_digest(self.ledger)),self.initial)

    def test_lock_carries_prior_key_hash_without_opening_key(self):
        initial = self.root/"earlier.json"
        initial.write_text(json.dumps(self.initial))
        files = ["ledger="+str(self.ledger)]
        lock = create(files,["answers="+str(initial)+"#key_sha256"])
        with self.assertRaisesRegex(ValueError,"roster"):
            check(lock,files)
        check(lock,[*files,"answers="+str(self.key)])
        path = self.root/"lock.json"
        path.write_text(json.dumps(lock))
        body = message("Seal predictions",path)
        for h in [file_digest(path),file_digest(self.ledger),file_digest(self.key)]:
            self.assertIn(h,body)
