"""Scores keep the original people and pictures as the resampling units."""
import numpy as np

from tools.late_voltage import crossed_hit_draws
from tools.pulse_jitter import trial_weights

DRAWS = 30000


def weights(table):
    return trial_weights(table['target'], table['subject'])


def summarize(table, catalog, columns, denominators, tail=None):
    counts = np.column_stack(list(columns.values())).astype(np.int64)
    scale = np.asarray(denominators, dtype=float)
    point = (weights(table)[:,None]*counts).sum(axis=0)/scale
    boot = crossed_hit_draws(table['target'], counts, table['subject'], table['item'], catalog, DRAWS)/scale
    result = {}
    for j,name in enumerate(columns):
        entry = dict(value=float(point[j]), ci95=np.quantile(boot[:,j],[.025,.975]).tolist())
        if tail is not None:
            entry['adjusted'] = np.quantile(boot[:,j],[tail,1-tail]).tolist()
        result[name] = entry
    return result


def point(table, counts, denominator):
    return float(np.sum(weights(table)*counts)/denominator)


def prefix_range(grid, passes):
    stop = next((k for k,v in enumerate(passes) if not v),len(grid))
    return dict(last_pass=grid[stop-1] if stop else None, first_failure=grid[stop] if stop<len(grid) else None)
