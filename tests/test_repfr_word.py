import unittest
from unittest.mock import patch

import numpy as np

from tools.fr_neural_wave import raw_spec
from tools.repfr_word import candidates, evaluate, select, similarities, wave_profile


class RepeatedWords(unittest.TestCase):
    def test_only_prospective_history_and_comparable_lags(self):
        def pairs(a, b):
            words = [str(x) for x in range(27)]
            for i in a:
                words[i] = "A"
            for i in b:
                words[i] = "B"
            block = dict(words=words, times=[2*i for i in range(27)], durations=[1.]*27)
            return list(candidates("P",0,1,block))
        good = pairs([1,5,12],[3,4,11])
        self.assertEqual(len(good),1)
        self.assertEqual(good[0][3]["align"],[1,0])
        self.assertEqual(good[0][3]["answers"],[1,0])
        self.assertFalse(pairs([1,4,5],[2,8,13]))
        self.assertFalse(pairs([1,12,14],[2,8,20]))

    def test_group_balances_both_orders_within_session(self):
        items = []
        for i,(s,d) in enumerate([(1,(True,False)),(2,(False,True)),(1,(False,True)),(1,(True,True))]):
            items.append((str(i),(f"a{i}",f"b{i}"),d,dict(session=s,list=i)))
        self.assertEqual(select(items),[[items[0][3],items[2][3]]])

    def test_second_templates_align_and_queries_can_repeat_choice(self):
        rng = np.random.default_rng(71)
        first = rng.normal(size=(2,2,4,5))
        second = first[::-1]
        query = first[[1,1]]
        result = similarities(np.stack([first,second,query]),[1,0])
        np.testing.assert_array_equal(np.argmax(result["combined"],axis=1),[1,1])
        np.testing.assert_array_equal(np.argmax(result["pre"],axis=1),[1,1])

    def test_fractional_bin_boundaries_cover_window(self):
        raw = np.arange(round(.4*512))[None,:]
        grid = [raw[0,round(i*.01*512):round((i+1)*.01*512)].mean() for i in range(40)]
        np.testing.assert_allclose(wave_profile(raw,512)[0],(grid-raw.mean())/raw.std())

    def test_version_belongs_to_correct_dataset(self):
        key = "SHA256E-s200--" + "a"*64 + ".edf"
        records = b"x +wrong#ds004789/source.edf\nx +right#ds005411/source.edf"
        with patch("tools.fr_neural_wave.git",side_effect=[key.encode(),records]):
            spec = raw_spec(None,{"source.edf":"key"},{key+".log.rmet":"versions"},"source.edf","ds005411")
        self.assertEqual((spec["version"],spec["dataset"]),("right","ds005411"))

    def test_no_usable_blocks_yield_no_evidence(self):
        plan = {"p":[[{},{}]]}
        rows = [dict(person="p",groups=[dict(status="list_sample_clock")])]
        self.assertEqual(evaluate(plan,rows),dict(people=0,queries=0,gate=False))
