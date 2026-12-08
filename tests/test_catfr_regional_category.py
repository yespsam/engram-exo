import unittest

from tools.catfr_personal_recall_inventory import coverage
from tools.catfr_regional_category import SHUFFLES, assign, evaluate


class RegionalCategoryTests(unittest.TestCase):
    def test_shuffle_depends_on_person_and_preserves_channels_sizes_and_input_order_invariance(self):
        groups = {"R/r":["a","b","c","d"],"L/r":["e","f","g","h","i"]}
        shuffled = assign(groups,"P",1)
        reordered = {r:list(reversed(ns)) for r,ns in reversed(list(groups.items()))}
        self.assertEqual(shuffled,assign(reordered,"P",1))
        self.assertNotEqual(shuffled,assign(groups,"Q",1))
        self.assertEqual({r:len(ns) for r,ns in shuffled.items()},{r:len(ns) for r,ns in groups.items()})
        self.assertEqual(sorted(sum(shuffled.values(),[])),sorted(sum(groups.values(),[])))

    def test_uncovered_people_contribute_only_to_full_cohort_and_shuffles_score_individually(self):
        qs = [dict(person=p,session=0,tool=1) for p in ("P","Q")]
        base = [[1.,1.],[-1.,-1.]]
        right = [[-3.,-3.],[3.,3.]]
        scores = [right]+[base,right]*(SHUFFLES//2)
        rows = [dict(person="P",session=0,region_channels={"A":4,"B":4},global_scores=base,region_scores=scores),
                dict(person="Q",session=0,region_channels={"A":4},global_scores=right)]
        data = evaluate({"groups":{"main":qs,"check":[]}},{"groups":{"main":rows,"check":[]}})
        self.assertEqual(data["main"]["eligible"],1)
        self.assertEqual(data["main"]["combined_credit"],4)
        self.assertEqual(data["main"]["methods"]["shuffle"]["mean"],.5)
        self.assertEqual(data["main"]["methods"]["global"]["mean"],0)
        self.assertFalse(data["check"]["gate"])
        self.assertFalse(data["main"]["gate"])

    def test_inventory_counts_distinct_earlier_spoken_words_before_both_test_lists(self):
        def item(n,tool,word,layout="A",delay=2):
            return dict(list=n,tool=tool,spoken=word,layout=layout,delay=delay,study_start=n*10,recall_end=n*10+9)
        qs = [item(1,0,"CAT"),item(2,0,"CAT"),item(3,1,"SAW"),item(4,0,"DOG"),item(5,1,"AXE")]
        self.assertEqual(coverage(qs)["matched"],1)
        qs[-1]["layout"] = "B"
        self.assertEqual(coverage(qs),{"matched":0,"before_layout_and_delay_match":1})
        qs[-1]["layout"] = "A"
        qs[2]["recall_end"] = qs[3]["study_start"]
        self.assertEqual(coverage(qs)["matched"],0)
        self.assertEqual(coverage(qs[3:],qs[:3])["matched"],1)
        self.assertEqual(coverage(qs[:1])["before_layout_and_delay_match"],-1)
