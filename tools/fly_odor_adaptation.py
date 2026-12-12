"""Compare transient cue adaptation with the original walk and a matched inertia control."""
import json

from tools import fly_two_step
from tools.fly_motion_clock import track
from tools.odor_walk import SEEDS as WALK_MASTERS, walk_positions
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 3419678201, 'replication': 3582917467}
RULES = ('baseline', 'odor_adaptation', 'step_inertia')


def seed_plan():
    roots = [PUBLIC]
    masters = list(WALK_MASTERS.values())
    for name in ('fly-fresh-clock', 'fly-two-step', 'fly-variance-restored',
                 'fly-port-pause', 'fly-local-odor', 'fly-balanced-cues', 'fly-step-inertia'):
        directory = PUBLIC.parent / name
        receipt = json.loads((directory / 'receipt.json').read_bytes())
        masters.extend(receipt['master_seeds'].values())
        roots.append(directory)
    return fly_two_step.seed_plan(SEEDS, masters, roots)


def trajectories(memory, a_side, seed):
    states, lengths = {}, {}
    for rule in RULES:
        path = walk_positions(memory, a_side, seed,
                              step_inertia=rule != 'baseline',
                              odor_adaptation=rule == 'odor_adaptation')
        states[rule], lengths[rule] = track(path, a_side)
    return states, lengths


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, trajectories, RULES)
