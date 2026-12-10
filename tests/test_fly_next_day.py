import tempfile
import unittest
from pathlib import Path

from tools import fly_next_day as lab


class NextDayTest(unittest.TestCase):
    def test_leave_one_out_missing_and_tie(self):
        rows = lab.predictions([0., 1., None, .5])
        self.assertEqual(rows[0], dict(own=0., other_mean=.75, half=.375))
        self.assertIsNone(rows[2])
        scored = lab.compare(rows, [0., None, .1, .5])
        self.assertEqual(scored["unscorable"], [2, 3])
        self.assertEqual(scored["counts"]["own"], dict(win=1, loss=0, tie=1))
        self.assertEqual(scored["mae_pp"]["other_mean"], 37.5)

    def test_separate_day_and_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            first, second, pred, receipt = [base / n for n in ("first", "second", "pred", "receipt")]
            first.write_bytes(lab.encoded(dict(day=1, values=[0.] * lab.N)))
            lab.predict(first, pred)
            second.write_bytes(lab.encoded(dict(day=2, values=[1.] * lab.N)))
            receipt.write_bytes(lab.encoded(lab.seal(first, second, pred)))
            pin = lab.digest(receipt.read_bytes())
            self.assertEqual(lab.score(second, pred, receipt, pin)["scored"], lab.N)
            with self.assertRaisesRegex(ValueError, "Receipt digest"):
                lab.score(second, pred, receipt, "0" * 64)
            for path in (second, pred):
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "sealed receipt"):
                    lab.score(second, pred, receipt, pin)
                path.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "session"):
                lab.predict(second, pred)
