import unittest

from tools.catfr_first_category import evaluate, match, trial


class FirstCategory(unittest.TestCase):
    def test_first_annotated_sound_and_lexicon(self):
        rows=[]
        def row(kind,t,word="",cat="",pos=-1):
            return dict(subject="P",session=1,experiment="catFR1",trial_type=kind,item_name=word,category=cat,
                        onset=t,sample=int(t*500),serialpos=pos,duration=1.,stim_file="wordpool_categorized_EN.txt",
                        response_time=t-28)
        lex={}
        for i,cat in enumerate(["BIRDS","TOOLS","FRUIT"]*4):
            word=f"W{i}"
            rows.append(row("WORD",i*2,word,cat,i+1))
            lex.setdefault(cat,[]).append(word)
        rows.extend([row("REC_START",28),row("REC_WORD",31,"W1","TOOLS"),row("REC_END",54)])
        q=trial(rows,"P",1,5,500,lex)
        self.assertEqual((q["tool"],q["spoken"],q["sample"]),(1,"W1",15500))
        self.assertIsNone(trial(rows+[row("REC_WORD_VV",30)],"P",1,5,500,lex))
        self.assertIsNone(trial(rows+[row("REC_WORD_VV",31)],"P",1,5,500,lex))
        del lex["TOOLS"]
        self.assertIsNone(trial(rows,"P",1,5,500,lex))

    def test_exact_position_latency_and_participant_exclusion(self):
        def q(p,l,kind,layout,delay):
            return dict(person=p,session=0,list=l,tool=kind,layout=layout,delay=delay)
        a=q("A",1,0,"ATT",2.0)
        t=q("A",2,1,"ATT",2.0)
        late=q("B",3,1,"ATT",3.1)
        changed=q("C",1,1,"TAT",2.0)
        self.assertFalse(match([a,t,late,changed]))
        good=q("D",1,1,"ATT",3.0)
        self.assertEqual(match([a,t,late,changed,good]),[[a,good]])

    def test_joint_and_individual_are_distinct(self):
        pair=[dict(tool=1,layout="ATX"),dict(tool=0,layout="ATX")]
        record=dict(status="usable",scores=[[10,1,0],[9,2,0]])
        result=evaluate(dict(pairs=[pair]),dict(predictions=[record]))
        self.assertEqual(result["methods"]["late"]["credit"],1)
        self.assertEqual(result["methods"]["individual_late"]["credit"],1)
        self.assertEqual(result["methods"]["individual_late"]["decisions"],2)
        self.assertEqual(result["methods"]["latency"]["credit"],.5)
        self.assertFalse(result["gate"])
