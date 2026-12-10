import unittest

from tools.extra_send_score import fill_unknowns


def reading(slot, first, last):
    return dict(slot=slot, signal_sha256="0"*64,
                reading=dict(decoded=first, readings=dict(first=first, last=last)))


class ExtraSendTest(unittest.TestCase):
    def test_extra_attempts_only_fill_agreed_directions(self):
        rows = [reading(1, "right", "right"), reading(2, "left", "right"), reading(3, None, None)]
        self.assertEqual(fill_unknowns("L???R?", [1, 2, 3], rows), "LR??R?")

    def test_missing_duplicate_or_already_delivered_attempt(self):
        r = reading(1, "left", "left")
        for targets, rows in (([1], []), ([1], [r, r]), ([0], [reading(0, "left", "left")])):
            with self.assertRaises(ValueError):
                fill_unknowns("R?", targets, rows)
