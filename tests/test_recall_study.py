import unittest

try:
    import numpy as np
    from tools import pulse_alignment as pa
    from tools.recall_study import budget, models as m
    from tools.recall_study.develop import folds
    from tools.recognition import fit_ridge, ridge_scores
except ModuleNotFoundError as exc:
    if exc.name not in ('numpy','scipy'):
        raise
    np=None


@unittest.skipIf(np is None,'requires research dependencies')
class RecallStudyTests(unittest.TestCase):
    def test_score_surface_matches_independent_reading_of_whole_mixed_wave(self):
        rng=np.random.default_rng(55)
        wave=rng.normal(size=(8,275,4))
        model=fit_ridge(m.bins(wave),np.tile([0,1],4))
        for pair in (None,2):
            pulse=m.bank(segment_ms=140,amplitude=.8,silent_pair=pair)
            bg=m.read_grid(wave,model)
            response=m.read_grid(pulse,model,response=True)
            for i,sign,d,j in [(0,1,30,16),(4,-1,150,190),(3,1,100,100)]:
                clean=wave[i]+sign*pulse[d]
                shifted=np.repeat(model['mean'].reshape(11,1,4),25,axis=1).reshape(275,4)
                index=np.arange(275)+m.OFF[j]//4
                mask=(index>=0)&(index<275)
                shifted[mask]=clean[index[mask]]
                direct=ridge_scores(model,m.bins(shifted[None]))[0]
                self.assertAlmostEqual(bg[i,j]+sign*response[d,j],direct,places=11)

    def test_uniform_error_enumeration_preserves_the_original_trial(self):
        rng=np.random.default_rng(11)
        bg=rng.normal(size=(2,201))
        response=rng.normal(size=(201,201))
        target=np.array([0,1])
        actual=np.array([70,100,130]);errors=np.array([-80,0,80]);mass=[1,2,1]
        count,n=budget.error_counts(bg,response,target,actual,errors,mass)
        expect=[sum(w*int(((bg[i,j+e//4]+(2*side-1)*response[j,j+e//4])>=0)==side)
                    for j in actual for e,w in zip(errors,mass)) for i,side in enumerate(target)]
        np.testing.assert_array_equal(count,expect)
        self.assertEqual(n,12)

    def test_zero_prior_and_polarity_symmetry(self):
        rng=np.random.default_rng(70)
        z=rng.normal(size=(10,201))
        cost=np.ones(201)
        l,p,n=m.likelihood_parts(z,cost,'gauss100')
        inverse,ip,in_=m.likelihood_parts(-z,cost,'gauss100')
        np.testing.assert_array_equal(l,inverse)
        np.testing.assert_array_equal(ip,n)
        q=m.posterior(l)
        np.testing.assert_allclose(q.sum(axis=1),1.)
        values,ti=m.read_methods(q,p,n,z,'mean')
        rev,_=m.read_methods(q,ip,in_,-z,'mean')
        np.testing.assert_allclose(values['evidence'],-rev['evidence'])
        np.testing.assert_array_equal(m.time_index(q,'zero'),np.full(10,m.CENTER))
        np.testing.assert_array_equal(ti,m.time_index(q,'mean'))

    def test_crossed_folds_cover_every_repeat_without_identity_overlap(self):
        p=np.repeat(np.arange(16),8);i=np.tile(np.repeat(np.arange(4),2),16)
        visited=np.zeros(len(p),int)
        for train,val in folds(dict(subject=p,item=i)):
            self.assertFalse(set(p[train])&set(p[val]))
            self.assertFalse(set(i[train])&set(i[val]))
            visited[val]+=1
        np.testing.assert_array_equal(visited,np.ones(len(p)))

    def test_default_bank_and_clipped_alignment(self):
        np.testing.assert_array_equal(m.bank()[:,:,0],pa.pulse_bank())
        with self.assertRaises(ValueError):
            budget.error_counts(np.zeros((1,201)),np.zeros((201,201)),np.array([1]),np.array([0]),[-4])
