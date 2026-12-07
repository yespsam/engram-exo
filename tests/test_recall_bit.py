import io
import itertools
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np

from tools.game_save import encode
from tools.recall_bit import MODELS, SCHEMA, TARGET_LOCK, conditional_test, digest, replay, wrong_counts
from tools.wave_archive import program_nor, zip_entry


class RecallBitTests(unittest.TestCase):
    def test_conditional_tail_matches_explicit_reorderings(self):
        ids = np.array([1, 1, 1, 1, 2, 2])
        studied = np.array([0, 0, 0, 1, 1, 1])
        report = np.array([1, 0, 0, 1, 1, 0])
        guess = np.array([1, 0, 1, 1, 1, 0])
        actual = conditional_test(ids, studied, report, guess)
        totals = [np.count_nonzero(guess == np.array(first + (1,) + second))
                  for first in itertools.permutations((1, 0, 0)) for second in itertools.permutations((1, 0))]
        self.assertAlmostEqual(actual["expected_matches"], np.mean(totals))
        self.assertAlmostEqual(actual["one_sided_p"], np.mean(np.array(totals) >= actual["observed_matches"]))

    def test_missing_and_boundary_responses_cannot_count_as_errors(self):
        counts = wrong_counts(np.array([0, 0, 1, 1]), np.array([-1, 1, 0, 1]), np.array([0, 1, 1, 1]))
        self.assertEqual(counts["all"], dict(trials=2, follows_report=1, follows_studied=1))
        self.assertEqual(counts["reported_left"]["follows_studied"], 1)

    def test_changed_decision_with_original_commitment_is_rejected(self):
        source = io.BytesIO()
        commitments = {}
        with zipfile.ZipFile(source, "w") as archive:
            for i, person in enumerate(json.loads(TARGET_LOCK.read_bytes())):
                row = dict(schema=SCHEMA, model_sha256=digest(MODELS.read_bytes()), person=int(person),
                           indices=[12], guesses=[1])
                commitments[person] = digest(encode(row))
                if i == 0:
                    row["guesses"] = [0]
                zip_entry(archive, f"{person}.nor", program_nor(encode(row)), zipfile.ZIP_DEFLATED)
            zip_entry(archive, "commitments.json", encode(commitments))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "changed.zip"
            path.write_bytes(source.getvalue())
            with self.assertRaisesRegex(ValueError, "does not match"):
                replay(path)
