import csv
import io
import unittest

from tools.fr_order import digest, json_bytes
from tools.peers_recall_questions import build
from tools.peers_concrete_recall import levels as reciprocal_levels, select as reciprocal_select
from tools.peers_personal_recall import levels, read_visit, select
from tools.peers_recall_wave_check import decode


def event(s,n,word,label,layout="AT"+"X"*22,shown=None):
    return dict(session=s,list=n,word=word,tag=label,layout=layout,position=layout.index(label),
                lag_ms=2000,words=shown or [word])


class PeersRecallTests(unittest.TestCase):
    def test_remove_test_words_even_if_only_presented_during_training(self):
        earlier = [event(0,1,"CAT","A"),event(0,2,"DOG","A"),event(0,3,"SAW","T"),event(0,4,"AXE","T")]
        later = [event(1,1,"LION","A"),event(1,2,"SPADE","T")]
        self.assertEqual(select("P",{0:earlier,1:later})[0]["same_session_layout"],2)
        earlier[0]["words"].append("SPADE")
        self.assertEqual(select("P",{0:earlier,1:later})[0]["same_session_layout"],1)
        maxima,plans = select("P",{0:earlier,1:later,2:[],3:[]})
        self.assertEqual(maxima["any_opposite"],-1)
        self.assertFalse(plans)

    def test_relaxed_groups_do_not_enter_exact_cohort(self):
        a,b = event(2,1,"CAT","A"),event(2,2,"AXE","T","TA"+"X"*22)
        self.assertNotIn("same_session_layout",levels(a,b))
        self.assertIn("same_session_counts_position",levels(a,b))
        b["session"] = 3
        self.assertNotIn("same_session_counts_position",levels(a,b))
        b["lag_ms"] = 3001
        self.assertEqual(levels(a,b),["any_opposite"])

    def test_first_vocalization_clocks_and_partial_session_identity(self):
        words = ["CAT","AXE"]+[f"W{i}" for i in range(22)]
        base = dict(subject="P",session="0",experiment="ltpFR2",trial="1",stim_file="wordpools/wasnorm_wordpool_576.txt")
        rows = [dict(base,trial_type="WORD",onset=i+1,sample=500*(i+1),item_name=w,item_num=i+1) for i,w in enumerate(words)]
        rows += [dict(rows[0],trial_type="REC_START",sample=15000,onset=30),
                 dict(rows[0],trial_type="REC_WORD",sample=16000,onset=32)]
        def analyze():
            buffer = io.StringIO()
            writer = csv.DictWriter(buffer,fieldnames=list(rows[0]),delimiter="\t")
            writer.writeheader()
            writer.writerows(rows)
            return read_visit(buffer.getvalue().encode(),"P",0,dict(TaskName="ltpFR2",SamplingFrequency=500,
                              RecordingDuration=100),set(words),{"CAT":"A","AXE":"T"})
        self.assertEqual(len(analyze()[1]),1)
        rows.append(dict(rows[-1],trial_type="REC_WORD_VV",onset=31,sample=15500))
        self.assertFalse(analyze()[1])
        rows.pop()
        rows[-1]["sample"] = 19000
        self.assertFalse(analyze()[1])
        rows[-1]["session"] = "n/a"
        self.assertEqual(analyze()[0],"unverified_event_identity")


    def test_reciprocal_questions_require_both_words_and_eight_distinct_early_answers(self):
        def row(s,n,word,shown):
            return dict(session=s,list=n,word=word,words=shown,sample=500,fs=500,lag_ms=2000,position=shown.index(word))
        early = [row(0,i,w,[w]) for i,w in enumerate("abcdefgh")]
        a,b = row(2,1,"R",["R","S"]),row(3,1,"S",["R","S"])
        visits = {0:early,1:[],2:[a],3:[b]}
        paths = {("P",2):"a.edf",("P",3):"b.edf"}
        self.assertIn("matched_position_and_latency",reciprocal_select("P",visits,paths)[1])
        early[0]["words"].append("S")
        self.assertFalse(reciprocal_select("P",visits,paths)[1])
        b["words"] = ["S","R"]
        self.assertEqual(reciprocal_levels(a,b),["reciprocal"])
        b["words"] = ["S","X"]
        self.assertFalse(reciprocal_levels(a,b))


    def test_hidden_answers_change_only_the_scoring_key(self):
        targets = [dict(session=s,list=1,word=w,sample=300,fs=500,path=str(s)) for s,w in [(2,"B"),(3,"A")]]
        plan = {"matched_position_and_latency":[dict(person="P",training=[],targets=targets)]}
        records = [dict(spec={"path":q["path"]},epochs=[[10,[.15,.65]],[20,[.15,.65]],[300,[-.75,-.25]]],
                        common_channels=["C1"]) for q in targets]
        def prepare():
            return build(plan,records,digest(json_bytes(plan)),digest(json_bytes(records)))
        inputs,key,_ = prepare()
        targets[0]["word"],targets[1]["word"] = targets[1]["word"],targets[0]["word"]
        new_inputs,new_key,_ = prepare()
        self.assertEqual(inputs,new_inputs)
        self.assertEqual(new_key,{k:1-v for k,v in key.items()})

    def test_signed_bdf_boundaries(self):
        raw = b"".join(x.to_bytes(3,"little",signed=True) for x in (0,-1,8388607,-8388608))
        self.assertEqual(decode(raw,3).tolist(),[0,-1,8388607,-8388608])
