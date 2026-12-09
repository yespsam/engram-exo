import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.confidence_rules import FIT_SEEDS, fit_limits, grade, load_profile
from tools.confidence_score import difference, gates, higher, tally, verify


def known_blocks():
    blocks = []
    for seed in FIT_SEEDS:
        # Five delivered Ls and four Rs per block, plus conflicts and dropouts.
        scores = [[-i, -12] for i in (1, 2, 5, 8, 9)] + [[i, 20] for i in (2, 3, 6, 9)]
        scores += [[-3, 3], None] + [None]*501
        blocks.append(dict(seed=seed, known="LR"*256, scores=scores, wave_sha256=["a"*64]*8))
    return blocks


class ConfidenceTests(unittest.TestCase):
    def test_quartile_per_predicted_direction(self):
        blocks = known_blocks()
        self.assertEqual(fit_limits(blocks), {"L": 2, "R": 2})
        for block in blocks:
            block["known"] = "RL"*256
        self.assertEqual(fit_limits(blocks), {"L": 2, "R": 2})

    def test_flag_uses_weaker_half_includes_boundary_and_excludes_nondelivery(self):
        result = grade([[-50, -2], [-3, -9], [0, 60], [8, 8], [-12, 12], None], {"L": 2, "R": 7})
        self.assertEqual(result, ("LLRRx-", "lolo.."))

    def test_calibration_receipt_and_refit_are_both_checked(self):
        data = dict(blocks=known_blocks(), limits={"L": 2, "R": 2})
        with TemporaryDirectory() as tmp:
            path, receipt = (Path(tmp)/n for n in ("profile.json", "receipt.json"))
            def write():
                path.write_text(json.dumps(data))
                receipt.write_text(json.dumps({path.name: hashlib.sha256(path.read_bytes()).hexdigest()}))
            write()
            self.assertEqual(load_profile(path, receipt)[0], data["limits"])
            path.write_bytes(path.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "digest"):
                load_profile(path, receipt)
            data["limits"]["L"] = 99
            write()
            with self.assertRaisesRegex(ValueError, "disagree"):
                load_profile(path, receipt)

    def test_count_uses_first_deliveries_and_selected_subset(self):
        a = tally("LRx-RL", "lo..lo", "RLLLLL", [0, 1, 2, 3, 5])
        self.assertEqual(dict(a), dict(low=1, low_wrong=1, other=2, other_wrong=1))
        self.assertEqual(difference(a), (1, 2))
        self.assertFalse(higher(tally("LR", "oo", "RR", range(2))))

    def test_gates_require_unrounded_gap_both_directions_and_six_sessions(self):
        group = dict(low=100, other=300, low_wrong=10, other_wrong=15)
        strata = dict(all=group, L=group, R=group)
        self.assertTrue(all(gates(strata, 6).values()))
        self.assertFalse(gates(strata, 5)["six_winning_scenes"])
        strata["all"] = dict(group, other_wrong=16)
        self.assertFalse(gates(strata, 6)["gap_at_least_5pp"])
        strata["R"] = dict(group, low=0, low_wrong=0)
        self.assertFalse(gates(strata, 6)["higher_in_R"])

    def test_cold_sidecar_binding_and_flag_tampering(self):
        cold = dict(first_sha="f"*64, first="L")
        margin = dict(profile_sha="p", first_sha="f"*64, wave_sha="a"*64, scores=[[-2,-1]], flags="o")
        record = dict(cold=cold, margin=margin)
        with self.assertRaisesRegex(ValueError, "flag"):
            verify(record, "example", 1, {"L": 2, "R": 1}, "p")
        margin["first_sha"] = "e"*64
        with self.assertRaisesRegex(ValueError, "archive"):
            verify(record, "example", 1, {"L": 2, "R": 1}, "p")
