"""Test shared consecutive exploration steps with unit marginal variance from the first frame."""
from itertools import islice
from math import sqrt

from tools import fly_two_step
from tools.odor_walk import STEPS, gaussian_steps
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 2214017093, 'replication': 2267061589}
RULES = ('baseline', 'variance_restored')


def seed_plan():
    masters = (*fly_two_step.OLD_MASTERS, *fly_two_step.SEEDS.values())
    roots = (*fly_two_step.OLD_ROOTS, PUBLIC.parent/'fly-two-step')
    return fly_two_step.seed_plan(SEEDS, masters, roots)


def restored_steps(seed):
    draws = gaussian_steps(seed)
    innovations = list(islice(draws, STEPS))
    previous_x, previous_y = next(draws)
    divisor = sqrt(2)
    for x, y in innovations:
        yield (previous_x+x)/divisor, (previous_y+y)/divisor
        previous_x, previous_y = x, y


def trajectories(memory, a_side, seed):
    return fly_two_step.paired_trajectories(memory, a_side, seed, RULES, restored_steps(seed))


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, trajectories, RULES)
