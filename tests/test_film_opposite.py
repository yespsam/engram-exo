import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from openpyxl import Workbook

from tools.film_opposite import credits, disjoint, representatives


class OppositeOrderTests(unittest.TestCase):
    def test_first_complete_unique_window_and_overlap(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "labels.xlsx"
            book = Workbook()
            sheet = book.active
            sheet.append(["movies", "scenes", "startsec_adj", "endsec_adj"])
            sheet.append(["6", "112", 0, 9])
            sheet.append(["6", "6000", 2, 3])
            sheet.append(["6", "113", 9, 10.5])
            book.save(path)
            self.assertEqual(representatives(path, {112: 6, 113: 6}), {112: 1})

    def test_maximum_disjoint_set_instead_of_first_fit(self):
        def question(participants):
            return dict(film=1, scenes=[4, 6], speakers=participants)
        a, b, c, d = [[p, 1, 1, 2] for p in ["08", "10", "16", "18"]]
        middle, left, right = question([a, b]), question([a, c]), question([b, d])
        self.assertEqual(disjoint([middle, left, right]), [left, right])

    def test_chronology_and_reversal_and_numerical_ties(self):
        np.testing.assert_array_equal(credits(np.array([.1, -.1, 1e-13])), [1, 0, .5])
