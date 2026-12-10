import unittest

try:
    from tools.laminar_agreement import align, blank, compare, decode
except ModuleNotFoundError as exc:
    if exc.name not in {'numpy', 'scipy'}:
        raise
    decode = None


@unittest.skipIf(decode is None, 'research dependencies unavailable')
class LaminarAgreementTests(unittest.TestCase):
    def test_receiver_refuses_reference_fields(self):
        with self.assertRaisesRegex(ValueError, 'blind fields'):
            decode({'intention': [0]})

    def test_mixed_reference_and_signal_availability(self):
        rows = [dict(person='P01', trial=i, first=a, last=b, eeg=1, eye=0, pre=0,
                     reason=None, status='delivered' if a == b else 'retry')
                for i, a, b in [(25, 1, 1), (26, 0, 0), (27, 0, 1)]]
        rows.append(dict(person='P01', **blank(28, 'missing_feedback_time')))
        keys = [dict(person='P01', trial=i, expected=y, intention=1)
                for i, y in [(25, 0), (26, None), (27, 1), (28, 0)]]
        people = {'P01': {'trials_in_file': 28}}
        align(people, rows, keys)
        totals = compare(list(zip(rows, keys)), 'expected')
        self.assertEqual((totals['wrong'], totals['correct'], totals['retry'], totals['unknown'],
                          totals['delivered_missing_reference']), (1, 0, 1, 1, 1))
        self.assertEqual(totals['ten_flash_hits']['delivered'], dict(scored=1, eeg=0, eye=1, pre=1))
        with self.assertRaisesRegex(ValueError, 'roster'):
            align(people, rows, keys[::-1])
        rows[2]['status'] = 'delivered'
        with self.assertRaisesRegex(ValueError, 'Status differs'):
            align(people, rows, keys)
