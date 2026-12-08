import unittest
from unittest.mock import patch

import numpy as np

from tools.repfr_report import balanced_side, clean_window, cross_person, evaluate
from tools.repfr_report_inventory import report_pairs


class OralReport(unittest.TestCase):
    def test_label_is_exactly_one_mention_in_the_correct_window(self):
        block=dict(words=["CAT","DOG","T","CAT","DOG","CAT","DOG"],
                   times=list(range(7)),durations=[.75]*7)
        rec=[("REC_START",9,""),("REC_WORD",10,"CAT"),("REC_END",20,"")]
        self.assertEqual(list(report_pairs(block,rec,set())),[(6,5)])
        self.assertEqual(list(report_pairs(block,rec,{"DOG"})),[])
        self.assertEqual(list(report_pairs(block,rec+[("REC_WORD",11,"CAT")],set())),[])
        self.assertEqual(list(report_pairs(block,rec+[("REC_WORD",24,"BAD")],set())),[])

    def test_matched_split_excludes_seen_words_and_balances_position(self):
        choices=[("1",("DOG","CAT"),[0,1,14,16]),("2",("BAT","CAR"),[0,2,19,18]),
                 ("3",("OAK","FOX"),[0,3,21,22])]
        result=balanced_side(choices,{"DOG"})
        self.assertEqual(result,[[0,2,19,18],[0,3,21,22]])

    def test_pre_window_does_not_overlap_previous_word(self):
        b=dict(words=["A","B"],times=[0,1],durations=[.75,.75])
        self.assertFalse(clean_window(b,1))
        b["times"][1]=2
        self.assertTrue(clean_window(b,1))

    def test_held_person_and_overlapping_donor_groups_are_removed(self):
        shape=(2,2,2,3,5)
        def pack(test,training):
            return dict(fit=np.ones(shape),held=np.ones((4,2,3,5)),train_words=[{training},{"K"}],
                        train_lists=[{training,"Q"},{"Z"}],held_words={test},held_list_words={test,"L"})
        rows={"a":({},pack("Q","A")),"b":({},pack("B","L"))}
        with patch("tools.repfr_report.decisions",return_value=np.ones((4,4))) as mock:
            cross_person(rows)
        self.assertEqual(rows["a"][0]["other_training_pairs"],0)
        self.assertEqual(rows["b"][0]["other_training_pairs"],2)
        mock.assert_called_once()

    def test_scoring_joins_sorted_blind_slots_and_correct_pair_direction(self):
        plan={"P":{"test":[[0,2,4,6],[0,4,9,8]],"train":[]}}
        row=dict(person="P",status="usable",scores=[[0,0,-1,1,0],[1,0,-1,1,1],
                                                     [1,0,-1,1,0],[0,0,-1,1,1]])
        result=evaluate(plan,[row])
        self.assertEqual(result["methods"]["post"]["credit"],2)
        self.assertEqual(result["methods"]["pre"]["credit"],1)
        self.assertEqual(result["methods"]["onset"]["credit"],8)
        self.assertFalse(result["gate"])
