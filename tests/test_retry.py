import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engram.retry import open_log, record
from tools.retry_score import check_attempts, load_sealed


class RetryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "log.db"
        self.first = dict(subject_id="s", source="synthetic_fixture", session_id="demo",
                          trial_id="t", delivery_status="retry")
        self.ok = dict(self.first, delivery_status="delivered", action="right")

    def test_only_requested_same_trial_gets_one_resend(self):
        with closing(open_log(self.path)) as db:
            record(db, self.first, 1)
            for field in ("session_id", "trial_id", "subject_id", "source"):
                other = "active_send_eeg" if field == "source" else "another"
                with self.subTest(field=field), self.assertRaises(ValueError):
                    record(db, dict(self.ok, **{field: other}), 2)
            self.assertEqual(record(db, self.ok, 2), "right")
            with self.assertRaises(ValueError):
                record(db, dict(self.ok, action="left"), 2)
            with self.assertRaises(ValueError):
                record(db, self.ok, 3)

    def test_concurrent_redelivery_after_restart_emits_one_action(self):
        with closing(open_log(self.path)) as db:
            record(db, self.first, 1)
        def deliver(_):
            with closing(open_log(self.path)) as db:
                return record(db, self.ok, 2)
        with ThreadPoolExecutor(max_workers=3) as pool:
            actions = list(pool.map(deliver, range(6)))
        self.assertEqual(actions.count("right"), 1)
        self.assertEqual(actions.count(None), 5)

    def test_first_missing_or_delivered_never_schedules_resend(self):
        with closing(open_log(self.path)) as db:
            for i, initial in enumerate((dict(self.first, delivery_status="unknown"), self.ok)):
                event = dict(initial, trial_id=str(i))
                record(db, event, 1)
                with self.assertRaises(ValueError):
                    record(db, dict(self.ok, trial_id=str(i)), 2)

    def test_reference_tampering_and_invented_action_rejected(self):
        for name, data in (("decisions.jsonl", b'{"id":"t"}\n'), ("references.json", b'{"t":"left"}')):
            (self.root / name).write_bytes(data)
        receipt = self.root / "receipt.json"
        receipt.write_text(json.dumps({p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in self.root.iterdir()}))
        load_sealed(self.root, receipt)
        (self.root / "references.json").write_text('{"t":"right"}')
        with self.assertRaisesRegex(ValueError, "digest"):
            load_sealed(self.root, receipt)
        with self.assertRaisesRegex(ValueError, "action"):
            check_attempts(dict(first=dict(readings=dict(first="right", last="left"),
                                           status="retry", action="right")))
