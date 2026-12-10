import unittest
from tools.bigp3_prompt import count_group, trial_row

try:
    import numpy as np
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, 'requires NumPy')
class PromptTransitionTests(unittest.TestCase):
    def row(self, target=1, choice=2, override=0, display=1, column=2):
        a = {'CurrentTarget': [target, 0], 'SelectedTarget': [0, choice], 'FakeFeedback': [0, override],
             'DisplayResults': [display, display], 'SelectedRow': [0, 1], 'SelectedColumn': [0, column]}
        return trial_row(0, 1, 1, 2, {k: np.asarray(v) for k,v in a.items()}, ['A', 'B'], 2)

    def test_override_display_and_coordinates(self):
        r = self.row(override=1)
        self.assertEqual((r['selected'], r['shown']), ('B','A'))
        self.assertIsNone(self.row(display=0)['shown'])
        self.assertIsNone(self.row(column=1)['shown'])

    def test_next_prompt_and_file_boundary(self):
        totals = count_group([{'trials':[self.row(), self.row(), self.row(target=2, override=1)]},
                              {'trials':[self.row(display=0)]}])
        self.assertEqual(totals['next_prompt_after_shown_error'],
                         dict(same_character=1, different_character=1, end_of_file=1, next_unknown=0))
        self.assertEqual(totals['shown_unscorable'], 1)
