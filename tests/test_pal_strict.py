import unittest

from tools.pal_strict import clean_lists


class ControlListTests(unittest.TestCase):
    def test_stimulation_anywhere_excludes_whole_list(self):
        def row(number, kind, marked="0", active="0"):
            return dict(list=str(number),trial_type=kind,stim_list=marked,stimulation=active)
        rows = [row(1,"STUDY_PAIR"),row(1,"TEST_PROBE"),
                row(2,"STUDY_PAIR"),row(2,"TEST_PROBE","1"),
                row(3,"STUDY_PAIR"),row(3,"STIM_ON"),
                row(4,"STUDY_PAIR"),row(4,"REC_EVENT","0","1"),
                row(5,"STUDY_PAIR","n/a"),row(6,"STUDY_PAIR","0","n/a"),
                row(7,"REC_EVENT"),row(-1,"STUDY_PAIR")]
        self.assertEqual(clean_lists(rows),{1})
