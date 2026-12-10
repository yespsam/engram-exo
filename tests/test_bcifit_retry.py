import unittest
from collections import Counter
from tools.bcifit_retry import audit_targets, compare_markers


class RetryEvidenceTests(unittest.TestCase):
    def test_displayed_backspace_is_not_a_target(self):
        data = {1: ['target', 'A'], 2: ['nontarget', '<'], 3: ['target', 'A']}
        self.assertEqual(audit_targets(data)['candidates'], [])

    def test_three_target_runs_and_ambiguous_boundary(self):
        data = {1: ['target', 'A'], 2: ['A', 'target'], 5: ['target', '<'], 9: ['target', 'A']}
        self.assertEqual(audit_targets(data)['candidates'], [['A', 1, 5, 9]])
        data[8] = ['target', 'B', 'C']
        self.assertEqual(audit_targets(data)['candidates'], [])
        self.assertEqual(audit_targets(data)['ambiguous_samples'], [8])

    def test_distinct_marker_type_and_offsets(self):
        raw = b'Mk1=Stimulus,S  2,4,1,0\nMk2=Response,R  2,4,1,0'
        result = compare_markers(raw, Counter({(3, 2): 1, (4, 7): 1}))
        self.assertEqual(result, dict(table_only=1, marker_only=0, other_markers={'Response/R  2': 1}))
