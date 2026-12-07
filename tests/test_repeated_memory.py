import json
import unittest

from tools.odor_memory import CUES
from tools.repeated_memory import Episodes, positional_view, read_positions


class RepeatedMemoryTests(unittest.TestCase):
    def test_zero_missing_and_never_recorded_survive_distinctly(self):
        m = Episodes()
        for reward in (0, 1):
            m.experience(CUES[0], reward)
        data = json.loads(m.save())
        del data["events"][1]
        r = Episodes.load(json.dumps(data))
        self.assertEqual(r.reports()[0], ("remembered", 0))
        self.assertEqual(r.reports()[1], ("missing_feedback", None))
        self.assertEqual(r.reports()[4], ("no_recorded_visit", None))
        r.experience(CUES[0], 0)
        old, gap, _, _, new, _, _ = Episodes.load(r.save()).reports()
        self.assertEqual([old, gap, new], [("remembered", 0), ("missing_feedback", None), ("remembered", 0)])

    def test_deleted_first_visit_does_not_shift_with_original_ids(self):
        memory = Episodes()
        memory.experience(CUES[0], 0)
        memory.experience(CUES[0], 1)
        data = json.loads(memory.save())
        del data["events"][0]
        damaged = json.dumps(data)
        self.assertEqual(read_positions(positional_view(damaged))[:2], [1, None])
        self.assertEqual(Episodes.load(damaged).reports()[:2], [("missing_feedback", None), ("remembered", 1)])

    def test_inconsistent_counters_and_duplicate_event_ids_rejected(self):
        m = Episodes()
        m.experience(CUES[1], 1)
        raw = json.loads(m.save())
        with self.assertRaises(ValueError):
            Episodes.load(json.dumps(dict(raw, last=[])))
        with self.assertRaises(ValueError):
            Episodes.load(json.dumps(dict(raw, events=raw["events"] * 2)))
        raw["events"][0][-1] = False
        with self.assertRaises(ValueError):
            Episodes.load(json.dumps(raw))
