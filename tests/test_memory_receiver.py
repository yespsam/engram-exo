import json
import unittest

try:
    from tools.memory_receiver import lookup, receive
except ModuleNotFoundError as exc:
    if exc.name not in {"numpy", "scipy"}:
        raise
    receive = None


@unittest.skipIf(receive is None, "requires research dependencies")
class MemoryReceiverTests(unittest.TestCase):
    def setUp(self):
        self.packet = {"schema": "reported-location/1", "subject": 3,
                       "source_trial_zero_based": [19, 7], "sides": [-1, 0]}
        self.cues = {"subject": 3, "source_trial_zero_based": [19, 7], "objects": ["pen", "cup"]}

    def test_unreported_side_survives_lookup(self):
        reply = receive("report", json.dumps(self.packet))
        self.assertEqual(lookup(reply, self.cues, "Pen")["side"], "unknown")
        self.assertEqual(lookup(reply, self.cues, "cup")["side"], "left")
        self.assertEqual(lookup(reply, self.cues, "cup")["source"], "report")

    def test_rejects_ambiguous_keys_and_reordered_cues(self):
        reply = receive("report", json.dumps(self.packet))
        self.cues["source_trial_zero_based"].reverse()
        with self.assertRaises(ValueError):
            lookup(reply, self.cues, "pen")
        self.packet["source_trial_zero_based"] = [19, 19]
        with self.assertRaises(ValueError):
            receive("report", json.dumps(self.packet))
