import unittest

try:
    from tools.cue_pair import Epoch, blind_score, foil_pairs, make_packet, reveal, same_sound_pairs
    import random
except ModuleNotFoundError as exc:
    if exc.name not in ('numpy', 'scipy'):
        raise
    Epoch = None


@unittest.skipIf(Epoch is None, 'requires research dependencies')
class CuePairTests(unittest.TestCase):
    def test_foil_is_local_unique_and_button_control_screens_both_members(self):
        trials = [Epoch(t,s,q,0.,0.) for t,s,q in [
            (4,'standard',True),(5,'noise',True),(6,'standard',False),
            (7,'noise',True),(8,'standard',True),(9,'noise',False),(48,'noise',True)]]
        found = foil_pairs(trials,'noise',1,True)
        self.assertEqual([(a.sample,b.sample) for a,b in found],[(5,4),(7,8)])

    def test_same_sound_swapped_truth_and_no_label_in_score_input(self):
        trials = [Epoch(t,'oddball',True,v,-v) for t,v in [(0,1.),(40,2.),(44,3.)]]
        self.assertEqual([(a.sample,b.sample) for a,b in same_sound_pairs(trials,1)],[(40,44)])
        packet,key = make_packet(trials,1,random.Random(1))
        self.assertEqual(packet[0],packet[1])
        self.assertEqual(set(packet[0]),{'high','pre','post'})
        self.assertEqual(reveal(key,blind_score(packet))['same_sound'],
                         dict(queries=2,post_hits=1.,pre_hits=1.))

    def test_ties_and_lower_voltage_for_standard(self):
        scores = blind_score([dict(high=False,post=[1,1],pre=[2,1])])
        total = reveal([dict(condition='target',candidates=[4,6],truth=6)],scores)['target']
        self.assertEqual(total,dict(queries=1,post_hits=.5,pre_hits=1.))
