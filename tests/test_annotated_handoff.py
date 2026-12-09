import unittest

from tools.annotated_handoff_score import (FLIP, annotated_payload, assess_gates, body_command,
                                           cold_archive, cold_state)
from tools.cup_locator_score import layout
from tools.tabletop_score import outcome


class AnnotatedHandoffTest(unittest.TestCase):
    def test_annotations_fill_only_photo_slots_and_mirror(self):
        seed = 73101
        slots, ballast = layout(seed)
        photos = [dict(box=[x, 0, 2, 2], size=[48, 16]) for x in (34, 11)*(len(slots)//2)]
        original = annotated_payload(dict(photos=photos), seed)
        self.assertEqual("".join(original[i] for i in slots), "RL"*(len(slots)//2))
        self.assertTrue(all(original[i] == b for i, b in enumerate(ballast) if b != "."))
        mirror = original.translate(FLIP)
        self.assertEqual("".join(mirror[i] for i in slots), "LR"*(len(slots)//2))
        with self.assertRaises(ValueError):
            annotated_payload(dict(photos=photos[1:]), seed)

    def test_incorrect_sender_input_rejected_before_archive_use(self):
        with self.assertRaisesRegex(ValueError, "correct side"):
            cold_archive(dict(input_sides="L"*192), "R"*192, 73101)

    def test_error_attribution_at_both_poses(self):
        for face in ("near", "far"):
            for read, x, drift, state, result in (
                    ("L", 12, 0, "correct", "retrieved"), ("L", 8, 1, "correct", "missed_grip"),
                    ("R", 12, 0, "reversed", "wrong_tray"), ("?", 12, 0, "unknown", "abstained")):
                self.assertEqual(cold_state(read, "L"), state)
                self.assertEqual(outcome(x, drift, face, body_command(read, face)), result)

    def test_gates_use_reaches_and_require_both_controls(self):
        arms = dict(own=dict(retrieved=65, wrong_tray=12, abstained=20),
                    swap=dict(retrieved=55), empty=dict(retrieved=55))
        self.assertTrue(all(assess_gates(arms, 100, 0, 0)[1].values()))
        arms["own"]["wrong_tray"] = 13
        arms["swap"]["retrieved"] = 56
        _, gates = assess_gates(arms, 100, 1, 1)
        self.assertFalse(any(gates.values()))
