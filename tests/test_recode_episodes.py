import unittest

from engram.recode_episode_reader import IDS, N, allocated, recall
from tools.recode_episode_score import field_origins


class RecodeEpisodeTests(unittest.TestCase):
    def test_archive_binds_inverse_table_to_allocated_fields_and_session(self):
        session = "mem64-initial-bias"
        first = [dict(subject_id="synthetic", session_id=session, trial_id=t, source="synthetic_fixture",
                      delivery_status="delivered", action="left") for t in IDS]
        selected = allocated(["delivered"] * len(IDS), "initial", "C")
        self.assertEqual(len(set(selected)), N)
        second = [dict(first[i], session_id=session+"-C", action="right") for i in selected]
        def bank(events):
            return dict(events=events, other_source_packets={}, archive_sha256="0"*64)
        answer = recall(bank(first[::-1]), bank(second[::-1]))["answers"]
        self.assertEqual(answer, [dict(object="cup", first="left", last="left")] * N)
        with self.assertRaisesRegex(ValueError, "allocation"):
            recall(bank(first), bank(second[:-1]))
        swapped = [dict(row, session_id="mem64-replication-bias-C") for row in second]
        with self.assertRaisesRegex(ValueError, "sessions"):
            recall(bank(first), bank(swapped))

    def test_inherited_errors_new_errors_cancellation_and_missing(self):
        left = dict(object="cup", first="left", last="left")
        old = dict(left, first="right")
        data = field_origins([left]*3, [old]*3, [dict(old, last="right"), left, dict(left, object=None, first=None)])
        self.assertEqual(data, dict(faithful_correct=4, inherited_old_error=1, new_error=1,
                                    cancelled_old_error=1, missing_old_wrong=1, missing_old_correct=1))
