import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.offset_rules import FIT_SEED, ZERO, fit_thresholds, load_profile, readings
from tools.offset_score import audit_checks, by_side


class ReceiverOffsetTests(unittest.TestCase):
    def test_only_labeled_fit_observations_determine_the_two_midpoints(self):
        labels = "LLLRRR"
        pairs = [[-10, -3], [-6, -7], None, [2, 0], [4, 5], None]
        self.assertEqual(fit_thresholds(labels, pairs), [-3, -2])
        self.assertEqual(fit_thresholds(labels[::-1], pairs[::-1]), [-3, -2])
        with self.assertRaises(ValueError):
            fit_thresholds("LR", [None, [3, 4]])

    def test_equal_scores_go_right_and_conflicts_and_dropouts_stay_distinct(self):
        self.assertEqual(readings([[-5, 1], [-4, 2], [-5, 2], None], [-4, 2]), "LRx-")
        with self.assertRaises(ValueError):
            readings([[False, 5]], ZERO)

    def test_public_profile_verifies_digest_and_refits_without_episode_keys(self):
        labels = "L"*256 + "R"*256
        scores = [[-4, -3]]*256 + [[5, 7]]*256
        with TemporaryDirectory() as tmp:
            p, r = (Path(tmp)/n for n in ("profile.json","receipt.json"))
            def pin():
                r.write_text(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest()}))
            def write(cuts):
                p.write_text(json.dumps(dict(seed=FIT_SEED, known=labels, scores=scores, thresholds=cuts)))
            write([0, 2])
            pin()
            self.assertEqual(load_profile(p,r)[0], [0, 2])
            write([1, 2])
            with self.assertRaisesRegex(ValueError, "receipt"):
                load_profile(p,r)
            pin()
            with self.assertRaisesRegex(ValueError, "fitting rule"):
                load_profile(p,r)

    def test_directions_use_all_sends_and_gate_uses_unrounded_gap(self):
        labels = "L"*256+"R"*256
        before = by_side("L"*160+"x"*96+"R"*120+"-"*136,labels)
        after = by_side("L"*146+"x"*110+"R"*134+"-"*122,labels)
        self.assertEqual(after["R"]["missing"],122)
        self.assertTrue(all(audit_checks(before,after).values()))
        after["L"]["correct"] += 1
        self.assertFalse(audit_checks(before,after)["gap_within_5pp"])

    def test_frozen_receiver_and_zero_margin_signs_agree_on_unseen_waves(self):
        from tools.budget_stress import calibration, signal
        from tools.offset_receiver import FixedReceiver, rows_at
        from tools.retry_simulation import decode

        cal = calibration()
        bits = [0,1]*12
        waves = [signal(bits, 79, i, 1, "dropout_run", 3) for i in range(len(bits))]
        scores, frozen = FixedReceiver(cal).measure(waves)
        self.assertEqual(rows_at(scores, ZERO, frozen), decode(cal, waves))
        self.assertEqual(scores[3:9], [None]*6)
        self.assertTrue(any(p is not None for p in scores))
