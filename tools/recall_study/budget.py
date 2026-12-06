"""Controlled error in a simulator-supplied time, conditional on the actual pulse time."""
import numpy as np

from . import models as m
from .metrics import point, summarize, prefix_range

GRID = tuple(range(0,201,20))
FOCUS = np.flatnonzero(np.abs(m.OFF)<=200)
TIGHT = np.flatnonzero(np.abs(m.OFF)<=40)


def error_counts(background, response, target, true_indices, errors, multiplicities=None):
    errors = np.asarray(errors)
    if np.any(errors % 4):
        raise ValueError('Error is off the observation clock')
    assumed = true_indices[:,None] + errors//4
    if assumed.min()<0 or assumed.max()>=len(m.OFF):
        raise ValueError('Requested alignment extends beyond score grid')
    if multiplicities is None:
        multiplicities = np.ones(len(errors),dtype=int)
    multiples = np.asarray(multiplicities)
    if len(multiples)!=len(errors) or np.any(multiples<0) or multiples.sum()==0:
        raise ValueError('Invalid error probability masses')
    contribution = response[true_indices[:,None],assumed]
    totals = np.empty(len(target),dtype=int)
    for i,side in enumerate(target):
        scores = background[i,assumed] + (2*side-1)*contribution
        totals[i] = np.sum(((scores>=0)==side)*multiples)
    return totals,int(len(true_indices)*multiples.sum())


def fixed_counts(background,response,target,indices):
    vals=background[:,m.CENTER,None]+(2*target-1)[:,None]*response[indices,m.CENTER]
    return ((vals>=0)==target[:,None]).sum(axis=1)


def grade(table,catalog,background,response):
    y = table['target']
    fixed = fixed_counts(background,response,y,FOCUS)
    columns,scales,ledger = {},[],{}
    for radius in GRID:
        e=np.arange(-radius,radius+1,4)
        counts,n=error_counts(background,response,y,FOCUS,e)
        gain=counts-fixed*len(e)
        columns[f'accuracy_{radius}']=counts
        columns[f'gain_{radius}']=gain
        scales.extend([n,n])
        ledger[f'budget_{radius}']=counts
    grid=summarize(table,catalog,columns,scales,tail=.05/(len(GRID)*2))
    diagnostics={}
    for name,errors,masses in [('early80',[-80],[1]),('late80',[80],[1]),
                               ('constant80',[-80,80],[1,1]),('mixed80',[-160,0,160],[1,2,1]),
                               ('constant20',[-20,20],[1,1]),('rare200',[-200,0,200],[1,18,1])]:
        count,n=error_counts(background,response,y,FOCUS,errors,masses)
        diagnostics[name]=point(table,count,n)
    for name,mult in [('half',.5),('double',2.)]:
        count,n=error_counts(background,mult*response,y,FOCUS,np.arange(-80,81,4))
        diagnostics[name]=dict(aligned=point(table,count,n),
                               fixed=point(table,fixed_counts(background,mult*response,y,FOCUS),len(FOCUS)))
    count,n=error_counts(background,response,y,TIGHT,np.arange(-80,81,4))
    diagnostics['tight']=dict(aligned=point(table,count,n),
                              fixed=point(table,fixed_counts(background,response,y,TIGHT),len(TIGHT)))
    return dict(grid=grid,diagnostics=diagnostics,fixed=point(table,fixed,len(FOCUS))),ledger


def ranges(cohorts):
    robust=[all(c['grid'][f'gain_{j}']['adjusted'][0]>0 for c in cohorts.values()) for j in GRID]
    target=[all(c['grid'][f'accuracy_{j}']['value']>=.7 and c['grid'][f'accuracy_{j}']['ci95'][0]>=.6
                for c in cohorts.values()) for j in GRID]
    return dict(gain=prefix_range(GRID,robust),target70=prefix_range(GRID,target))
