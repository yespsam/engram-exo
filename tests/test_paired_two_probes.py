import unittest

try:
    from tools.paired_two_probes import classify
except ModuleNotFoundError as exc:
    if exc.name not in {'numpy', 'scipy'}:
        raise
    classify = None


@unittest.skipIf(classify is None, 'requires research dependencies')
class OppositeProbeTests(unittest.TestCase):
    def test_balanced_orders(self):
        for cues in (['left','right'], ['right','left']):
            self.assertEqual(classify(cues,cues),'correct')
            self.assertEqual(classify(cues,cues[::-1]),'swapped')
            for side in cues:
                self.assertEqual(classify(cues,[side,side]),'unilateral_'+side)
                self.assertEqual(classify(cues,[None,side]),'indeterminate')
                self.assertEqual(classify(cues,[side,None]),'indeterminate')
