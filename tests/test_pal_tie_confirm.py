import unittest

from tools import pal_single as study
from tools import pal_tie_confirm as confirm


class ConfirmationTests(unittest.TestCase):
    def test_third_session_uses_its_own_source_manifest(self):
        self.assertEqual(study.sources("R1002P",2),study.THIRD_SOURCES)
        self.assertNotEqual(study.sources("R1002P",1),study.THIRD_SOURCES)
        with self.assertRaises(ValueError):
            study.sources("R1002P",3)

    def test_leave_one_out_finds_single_driver_and_ignores_no_tie_for_directions(self):
        rows = dict(a=dict(eligible=10,tied=4,delta=3.),b=dict(eligible=8,tied=2,delta=-1.),
                    c=dict(eligible=7,tied=1,delta=0.),d=dict(eligible=5,tied=0,delta=0.))
        sensitivity = confirm.sensitivity(rows)
        self.assertEqual((sensitivity["positive"],sensitivity["negative"],sensitivity["unchanged"]),(1,1,1))
        self.assertEqual((sensitivity["leave_one_out_min"],sensitivity["leave_one_out_max"]),(-1.,3.))
        self.assertEqual(sensitivity,confirm.sensitivity(rows))
