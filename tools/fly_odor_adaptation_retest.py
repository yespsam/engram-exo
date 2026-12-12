"""Replay the locked odor-adaptation comparison on two held-out synthetic histories."""
import json

from tools import fly_two_step
from tools.fly_odor_adaptation import RULES, trajectories
from tools.odor_walk import SEEDS as WALK_MASTERS
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 3724819057, 'replication': 3895602143}


def seed_plan():
    roots = [PUBLIC]
    masters = list(WALK_MASTERS.values())
    for name in ('fly-fresh-clock', 'fly-two-step', 'fly-variance-restored',
                 'fly-port-pause', 'fly-local-odor', 'fly-balanced-cues',
                 'fly-step-inertia', 'fly-odor-adaptation'):
        directory = PUBLIC.parent / name
        receipt = json.loads((directory / 'receipt.json').read_bytes())
        masters.extend(receipt['master_seeds'].values())
        roots.append(directory)
    return fly_two_step.seed_plan(SEEDS, masters, roots)


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, trajectories, RULES)
