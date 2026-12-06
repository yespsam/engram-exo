"""Independently reweight original trial ledgers and check the published uncertainty intervals."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.linalg.blas import dgemm


def crossed_scores(person, item, target, catalog, values):
    people, rows=np.unique(person, return_inverse=True)
    ids={name:i for i,name in enumerate(catalog)}
    columns=np.array([ids[name] for name in item])
    if len(set(zip(rows,columns)))!=len(target):
        raise ValueError('Repeated person/item in held-out ledger')
    n,m=len(people),len(catalog)
    rng=np.random.default_rng(519)
    pw=rng.multinomial(n,np.full(n,1/n),30000)
    iw=rng.multinomial(m,np.full(m,1/m),30000)
    membership=np.eye(2*n)[2*rows+target]
    def score(p,i):
        trial=i[:,columns]
        count=dgemm(1.,trial,membership).reshape(len(p),n,2)
        valid=p*(count.min(axis=2)>0)
        useful=valid.sum(axis=1)>0
        mass=trial*valid[:,rows]/np.maximum(1.,count[:,rows,target])
        return dgemm(1.,mass,values)[useful]/(2*valid[useful].sum(axis=1)[:,None])
    point=score(np.ones((1,n)),np.ones((1,m)))[0]
    draws=np.concatenate([score(pw[j:j+256],iw[j:j+256]) for j in range(0,len(pw),256)])
    return point,draws


def check(scores,ledgers):
    parts={k:json.loads((scores/f'{k}.json').read_text())['results'] for k in ('budget','simulated','real')}
    for batch in ('same_day','next_day'):
        entries=[]
        def add(col,record,tail):
            entries.append((np.asarray(col,float),record,tail))
        with np.load(ledgers/f'{batch}.npz') as rows:
            y=rows['target']
            off=np.arange(-400,401,4)
            use=np.abs(off)<=200
            hits={k:(rows[f'sim_{k}'][:,use]==y[:,None]).mean(1) for k in ('fixed','selected','oracle')}
            hits.update(gain=hits['selected']-hits['fixed'],remaining=hits['oracle']-hits['selected'])
            for k,v in hits.items():
                add(v,parts['simulated'][batch]['main'][k],.0125)
            real={k:(rows[f'real_{k}']==y).astype(float) for k in ('fixed','selected','ocular','combined')}
            real.update(gain=real['selected']-real['fixed'],over_eye=real['selected']-real['ocular'],
                        incremental=real['combined']-real['ocular'],click=rows['click']==y)
            for k,v in real.items():
                add(v,parts['real'][batch]['scores'][k],.0125)
            grid=parts['budget']['cohorts'][batch]['grid']
            for radius in range(0,201,20):
                v=rows[f'budget_{radius}']/(use.sum()*(radius//2+1))
                add(v,grid[f'accuracy_{radius}'],.05/22)
                add(v-hits['fixed'],grid[f'gain_{radius}'],.05/22)
            point,draws=crossed_scores(rows['subject'],rows['item'],y,rows['catalog'],
                                      np.column_stack([v for v,_,_ in entries]))
            for j,(_,record,tail) in enumerate(entries):
                np.testing.assert_allclose(point[j],record['value'],atol=1e-12)
                np.testing.assert_allclose(np.quantile(draws[:,j],[.025,.975]),record['ci95'],atol=1e-12)
                np.testing.assert_allclose(np.quantile(draws[:,j],[tail,1-tail]),record['adjusted'],atol=1e-12)
    print('Verified both cohorts: 70 estimates and their 140 intervals.')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scores',type=Path)
    parser.add_argument('ledgers',type=Path)
    args=parser.parse_args()
    check(args.scores,args.ledgers)
