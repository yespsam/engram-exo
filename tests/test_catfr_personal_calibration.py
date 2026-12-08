import unittest

from tools.catfr_region_inventory import regional_counts
from tools.catfr_category_ranking_check import score
from tools.catfr_personal_calibration import allowed_lists, choose_question, make_pairs, summarize


class PersonalThreshold(unittest.TestCase):
    def test_stimulation_metadata(self):
        blank=dict(trial_type="WORD",list="1",stim_list="0",stimulation="0")
        self.assertEqual(allowed_lists([blank],True),{1})
        for flag in (dict(stim_list="n/a"),dict(stim_list="1"),dict(stimulation="1")):
            self.assertFalse(allowed_lists([dict(blank,**flag)],True))
        self.assertFalse(allowed_lists([blank,dict(blank,trial_type="STIM_ON")],True))

    def test_match_reference_and_chronology(self):
        def block(t,w,c):
            return dict(words=["PEAR",w],categories=["FRUIT",c],times=[t,t+2],samples=[t*500,(t+2)*500],
                        durations=[1.,1.])
        blocks={i:block(10*i,w,c) for i,(w,c) in enumerate((("CROW","BIRDS"),("FORK","TOOLS"),
                                                              ("DUCK","BIRDS"),("RAKE","TOOLS")),1)}
        split={b["words"][1]:("train" if i<=2 else "test") for i,b in blocks.items()}
        seen={b["words"][1]:b["times"][1] for b in blocks.values()}
        def chosen():
            pairs=make_pairs(blocks,split,500,seen)
            return choose_question(blocks,pairs,"catFR1","p",1)
        self.assertTrue(chosen()[1]["strict"])
        blocks[1]["words"][1]="RAVEN"
        split["RAVEN"]="train"
        self.assertFalse(chosen()[1]["strict"])
        seen["DUCK"]=1.
        self.assertIsNone(chosen())

    def test_reference_midpoint_uses_only_early_observations(self):
        q=dict(tool=[0,1])
        data=dict(scores=[[8,0],[10,0],[7,0],[11,0]])
        result=summarize([(q,data)])["methods"]
        self.assertEqual(result["post_personal"]["credit"],2.)
        self.assertEqual(result["post_fixed"]["credit"],1.)
        # Deliberately reverse late ordering; calibration must not flip polarity or fit test labels.
        data["scores"][-2:]=[[11,0],[7,0]]
        self.assertEqual(summarize([(q,data)])["methods"]["post_personal"]["credit"],0.)
        self.assertFalse(summarize([])["gate"])

    def test_ranking_uses_paired_windows(self):
        q=dict(person="p",tool=1,tool_later=0)
        r=dict(person="p",status="usable",scores=[[3,3,0,0],[4,2,0,0]])
        out=score(dict(train=[],test=[q]),dict(train=[],test=[r]))
        self.assertEqual(out["paired_post_vs_pre"]["wins"],1)
        self.assertEqual(out["methods"]["post"]["credit"],1)
        self.assertFalse(out["ranking_gate"])

    def test_bipolar_endpoints_must_agree_on_region_and_hemisphere(self):
        contacts=[dict(name=n,hemisphere=h,**{"ind.region":r}) for n,h,r in
                  (("A-1","L","insula"),("A2","L","insula"),("A3","R","insula"),("A4","L","other"))]
        channels=[dict(name="A-1-"+other,reference="bipolar",type="SEEG") for other in ("A2","A3","A4")]
        self.assertEqual(regional_counts(contacts,channels),{("L","insula"):1})
