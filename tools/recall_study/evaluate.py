"""Evaluate the locked models on the two original, paired held-out cohorts."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from tools import early_recall, pulse_jitter as pj
from tools.recognition import apply_ridge, fit_ridge
from . import budget, models as m
from .develop import load_training, fingerprint
from .metrics import summarize, point

SELECTION=Path(__file__).resolve().parents[2]/'docs/research-50-selection.json'


def evaluate_pulse(table, calibration, selection, clean_grid, model, pulse, indices, polarity=None, oracle_grid=None):
    sides=table['target']
    signs=2*(sides if polarity is None else polarity)-1
    background=calibration.background(table['trace'])
    projected=calibration.response(pulse[indices])
    delta=m.read_grid(pulse[indices],model,response=True) if oracle_grid is None else oracle_grid[indices]
    shape=(len(sides),len(indices))
    output={k:np.empty(shape,dtype=np.int8) for k in ('fixed','selected','oracle')}
    times=np.empty(shape,dtype=np.int16)
    for i,sign in enumerate(signs):
        logtime,plus,minus=m.likelihood_parts(background[i]+sign*projected,calibration.cost,selection['prior'])
        scores=clean_grid[i]+sign*delta
        rules,ti=m.read_methods(m.posterior(logtime),plus,minus,scores,selection['time'])
        output['fixed'][i]=rules['fixed']>=0
        output['selected'][i]=rules[selection['reader']]>=0
        output['oracle'][i]=scores[np.arange(len(indices)),indices]>=0
        times[i]=m.OFF[ti]
    return output,times


def trial_hits(pred,y):
    return (pred==y[:,None]).sum(axis=1)


def simulated(table,catalog,calibration,selection,clean_grid,model,pulse,response):
    y=table['target']
    allidx=np.arange(len(m.OFF))
    predictions,times=evaluate_pulse(table,calibration,selection,clean_grid,model,pulse,allidx,oracle_grid=response)
    ledger={f'sim_{k}':v for k,v in predictions.items()}
    ledger['estimated_ms']=times
    stress={}
    for j in (40,200,400):
        keep=np.abs(m.OFF)<=j
        totals={k:trial_hits(v[:,keep],y) for k,v in predictions.items()}
        stress[f'width_{j}']={k:point(table,v,keep.sum()) for k,v in totals.items()}
    focus=budget.FOCUS
    vals={k:trial_hits(v[:,focus],y) for k,v in predictions.items()}
    vals.update(gain=vals['selected']-vals['fixed'],remaining=vals['oracle']-vals['selected'])
    main=summarize(table,catalog,vals,[len(focus)]*len(vals),tail=.025/2)
    e=abs(times[:,focus]-m.OFF[focus])
    timing=dict(mae_ms=point(table,e.sum(1),len(focus)),within40=point(table,(e<=40).sum(1),len(focus)),
                zero_mae_ms=float(abs(m.OFF[focus]).mean()),zero_within40=float((abs(m.OFF[focus])<=40).mean()))
    people={}
    for p in np.unique(table['subject']):
        t=table['subject']==p
        ww=pj.trial_weights(y[t],table['subject'][t])
        people[str(p)]=float(np.sum(ww*vals['gain'][t])/len(focus))
    settings={'half':m.bank(amplitude=pj.AMPLITUDE/2),'double':m.bank(amplitude=2*pj.AMPLITUDE),
              'short':m.bank(segment_ms=60),'long':m.bank(segment_ms=140)}
    settings.update({f'drop_{k}':m.bank(silent_pair=k) for k in range(4)})
    rng=np.random.default_rng(610)
    sham=y.copy()
    for person in np.unique(table['subject']):
        mask=table['subject']==person
        sham[mask]=rng.permutation(sham[mask])
    settings['sham']=pulse
    for name,pattern in settings.items():
        pred,_=evaluate_pulse(table,calibration,selection,clean_grid,model,pattern,focus,
                              polarity=sham if name=='sham' else None)
        stress[name]={k:point(table,trial_hits(v,y),len(focus)) for k,v in pred.items()}
    return dict(main=main,timing=timing,stress=stress,participant_delta=people),ledger


def real_test(table,catalog,likelihood,selection,fill,models):
    f=m.real_features(table['trace'],likelihood,selection['prior'],selection['time'],fill)
    selected=f[selection['real']]
    designs=dict(fixed=f['fixed'],selected=selected,ocular=table['ocular'],
                 combined=np.column_stack([selected,table['ocular']]))
    pred={k:apply_ridge(models[k],v) for k,v in designs.items()}
    y=table['target']
    hits={k:(v==y).astype(int) for k,v in pred.items()}
    hits.update(gain=hits['selected']-hits['fixed'],over_eye=hits['selected']-hits['ocular'],
                incremental=hits['combined']-hits['ocular'],click=(table['click']==y).astype(int))
    summary=summarize(table,catalog,hits,[1]*len(hits),tail=.025/2)
    errors=table['click']!=y
    how_many={k:int(((pred['selected']==ref)&errors).sum()) for k,ref in [('target',y),('click',table['click'])]}
    permutation=early_recall.permutation_test(y,pred['selected'],table['subject'],draws=5000)
    return dict(scores=summary,wrong_click=how_many,permutation=permutation),{f'real_{k}':v for k,v in pred.items()}


def run(same_cache,next_cache,output,ledger_dir=None,fetch=False):
    output.mkdir(parents=True,exist_ok=True)
    if ledger_dir is not None:
        ledger_dir.mkdir(parents=True,exist_ok=True)
    locked=json.loads(SELECTION.read_text())
    selection=locked['selected']
    train,frozen=load_training(same_cache,fetch)
    if fingerprint(train)!=locked['training_sha256']:
        raise ValueError('Training rows differ from frozen model selection')
    w,y=train['trace'],train['target']
    likelihood=m.Likelihood(m.coarse(w),selection['noise'])
    fill=m.bins(w).mean(axis=0)
    features=m.real_features(w,likelihood,selection['prior'],selection['time'],fill)
    chosen=features[selection['real']]
    real_models={k:fit_ridge(f,y) for k,f in dict(fixed=features['fixed'],selected=chosen,ocular=train['ocular'],
                                                  combined=np.column_stack([chosen,train['ocular']])).items()}
    pulse=m.bank()
    model=m.fit_pulse(w,y)
    response=m.read_grid(pulse,model,response=True)
    budgets,simulated_scores,reals,counts={},{},{},{}
    for name,items,table,_ in early_recall.evaluation_cohorts(same_cache,next_cache,frozen,fetch,m.signals):
        clean_grid=m.read_grid(table['trace'],model)
        budgets[name],bdata=budget.grade(table,items,clean_grid,response)
        simulated_scores[name],sdata=simulated(table,items,likelihood,selection,clean_grid,model,pulse,response)
        reals[name],rdata=real_test(table,items,likelihood,selection,fill,real_models)
        counts[name]=dict(trials=len(table['target']),participants=len(np.unique(table['subject'])),items=len(items))
        if ledger_dir is not None:
            np.savez_compressed(ledger_dir/f'{name}.npz',catalog=np.asarray(items,dtype=str),
                                item=np.asarray(table['item'],dtype=str),subject=table['subject'],target=table['target'],
                                click=table['click'],source_index=table['source_index'],**bdata,**sdata,**rdata)
    parts=dict(budget=dict(cohorts=budgets,ranges=budget.ranges(budgets)),simulated=simulated_scores,real=reals)
    for key,value in parts.items():
        early_recall.write_json(output/f'{key}.json',dict(selection_sha256=hashlib.sha256(SELECTION.read_bytes()).hexdigest(),
                                                         counts=counts,results=value))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('same_cache',type=Path)
    parser.add_argument('next_cache',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--ledger-dir',type=Path)
    parser.add_argument('--fetch',action='store_true')
    args=parser.parse_args()
    run(args.same_cache,args.next_cache,args.output,args.ledger_dir,args.fetch)
