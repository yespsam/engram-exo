import json
import unittest

from tools.odor_memory import CUES, Memory
from tools.odor_memory_foils import corroborated


class OdorMemoryTests(unittest.TestCase):
    def test_order_collision_in_weights_but_not_in_full_archive(self):
        forward, backward = Memory(), Memory()
        events = [(CUES[0], 1), (CUES[1], -1)]
        for model, history in ((forward, events), (backward, reversed(events))):
            for cue, outcome in history:
                model.experience(cue, outcome)
        self.assertEqual(forward.save("weights_only"), backward.save("weights_only"))
        self.assertNotEqual(forward.save(), backward.save())
        self.assertIsNone(Memory.load(forward.save("weights_only")).answers()["order"][0])
        self.assertTrue(Memory.load(forward.save()).answers()["order"][0])
        self.assertFalse(Memory.load(backward.save()).answers()["order"][0])

    def test_no_feedback_or_answers_in_readonly_recall(self):
        memory = Memory()
        memory.experience(CUES[0], -1)
        snapshot = memory.save()
        after = Memory.load(snapshot)
        self.assertEqual(after.answers(masked=True)["association"][0], -1)
        self.assertEqual(snapshot, after.save())
        packet = json.loads(snapshot)
        packet["rewarded"] = ["A"]
        with self.assertRaises(ValueError):
            Memory.load(json.dumps(packet))

    def test_unseen_cue_can_become_observationally_identical(self):
        m = Memory()
        m.experience(CUES[0], 1)
        original = CUES[0]
        replace = min(set(range(64)) - set(original))
        near = tuple(sorted((*original[1:], replace)))
        self.assertIsNone(corroborated(m, near))
        masked_new = tuple(i for i in near if i != replace)
        self.assertEqual(original[1:], masked_new)
        self.assertEqual(corroborated(m, masked_new), 1)
        self.assertIsNone(corroborated(m, original[:6]))

    def test_empty_or_tied_slots_are_unknown(self):
        m = Memory()
        self.assertIsNone(m.position(CUES[0]))
        for _ in range(2):
            m.experience(CUES[0], 1)
        self.assertIsNone(m.position(CUES[0]))
        self.assertIsNone(corroborated(m, CUES[0]))
