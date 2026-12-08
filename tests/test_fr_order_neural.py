import unittest

import numpy as np

from tools.fr_neural_wave import EpochReader, Unusable
from tools.fr_order_neural import anchors, credits, events_for, fit_predict
from tools.peers_recall_wave_check import read_window


def fake_source(names=None):
    names = names or ["A", "B", "C", "D", "EDF Annotations"]
    widths = [250, 250, 250, 250, 4]
    head = bytearray(b" " * 256)
    def field(offset, size, value):
        head[offset:offset+size] = str(value).encode().ljust(size)
    field(0,8,0)
    field(184,8,256*(len(names)+1))
    field(192,44,"EDF+C")
    field(236,8,3)
    field(244,8,1)
    field(252,4,len(names))
    for size, values in [(16,names),(80,[""]*5),(8,["uV"]*5),(8,[-10]*5),(8,[10]*5),
                         (8,[-32768]*5),(8,[32767]*5),(80,[""]*5),(8,widths),(32,[""]*5)]:
        for v in values:
            head.extend(str(v).encode().ljust(size))
    for r in range(3):
        for c,k in enumerate(widths):
            head.extend((1000*c + r*k + np.arange(k)).astype("<i2").tobytes())
    class Source:
        spec = {"size": len(head)}
        def read(self,start,stop):
            return bytes(head[start:stop])
    return Source()


class NeuralOrderTests(unittest.TestCase):
    def test_calibrated_edf_accepts_explicit_eeg_type_and_excludes_ambiguous_labels(self):
        names = ["EEG A","B","EEG B","EOG D","EDF Annotations"]
        signals = read_window(fake_source(names),"edf",250,260,set("ABD"),signals=True)
        self.assertEqual(set(signals),{"A"})
        np.testing.assert_allclose(np.diff(signals["A"]),20/65535)

    def test_edf_record_boundaries_and_irregular_annotation_width(self):
        edf = EpochReader(fake_source(),{k:250 for k in "ABCD"},250)
        x,y = edf.windows(230,490,100)
        np.testing.assert_array_equal(x[2], 2230+np.arange(100))
        np.testing.assert_array_equal(y[0], 490+np.arange(100))
        with self.assertRaises(Unusable):
            edf.windows(-1,20,10)

    def test_prior_vocalization_and_target_identity(self):
        def row(kind, onset, word="", serial=0):
            return dict(trial_type=kind, onset=str(onset),sample=str(round(onset*500)+444),
                        item_name=word,serialpos=str(serial),list="1",response_time=str(onset-30))
        rows = [row("WORD", i,str(i),i) for i in range(1,13)]
        rows += [row("REC_START",30),row("REC_END",60),row("REC_WORD",34,"10"),row("REC_WORD",40,"2")]
        event = events_for(rows,1,"2","10")
        self.assertFalse(event[-1])
        self.assertTrue(anchors(rows,event,500)["first_voice"])
        rows.append(row("REC_WORD_VV",32.6))
        with self.assertRaisesRegex(Unusable,"prior_or_simultaneous"):
            anchors(rows,events_for(rows,1,"2","10"),500)

    def test_predictions_do_not_depend_on_test_labels(self):
        train = [dict(person=str(i//2),behavior=[i],neural=i%2,truth=i%2) for i in range(12)]
        held = [dict(person="held",behavior=[3],neural=1,truth=0)]
        first = fit_predict(train,held,"neural")
        held[0]["truth"]=1
        np.testing.assert_array_equal(first,fit_predict(train,held,"neural"))
        self.assertEqual(credits(np.array([0.]),np.array([1]))[0],0.5)
