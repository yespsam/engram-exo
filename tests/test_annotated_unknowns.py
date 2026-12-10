from itertools import product
import unittest

from engram.probe_reader import LABEL
from engram.retest_policy import final_label
from tools.annotated_unknowns import unknown_reason


class UnknownTraceTest(unittest.TestCase):
    def test_only_unknown_paths_are_categorized(self):
        for first, second in product(LABEL, (None, *LABEL)):
            with self.subTest(first=first, second=second):
                if final_label(LABEL[first], LABEL.get(second)) is not None:
                    with self.assertRaises(ValueError):
                        unknown_reason(first, second)
                elif second is None:
                    self.assertEqual(unknown_reason(first, second), "no_retest")
                elif first in "LR":
                    self.assertEqual(unknown_reason(first, second), "opposite_delivered_directions")
                else:
                    self.assertEqual(unknown_reason(first, second), "no_direction_on_either_attempt")
