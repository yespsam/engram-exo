"""Compare the original walk to guidance within one standard deviation of each odor port."""
from tools import fly_port_pause, fly_two_step, fly_variance_restored
from tools.fly_motion_clock import track
from tools.odor_walk import walk_positions
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 2750193467, 'replication': 2816037593}
RULES = ('baseline', 'local_odor')
ODOR_RADIUS = 0.50


def seed_plan():
    old_masters = (*fly_two_step.OLD_MASTERS, *fly_two_step.SEEDS.values(),
                   *fly_variance_restored.SEEDS.values(), *fly_port_pause.SEEDS.values())
    roots = (*fly_two_step.OLD_ROOTS, PUBLIC.parent/'fly-two-step',
             PUBLIC.parent/'fly-variance-restored', PUBLIC.parent/'fly-port-pause')
    return fly_two_step.seed_plan(SEEDS, old_masters, roots)


def trajectories(memory, a_side, seed):
    states, lengths = {}, {}
    for rule, radius in zip(RULES, (None, ODOR_RADIUS)):
        path = walk_positions(memory, a_side, seed, odor_radius=radius)
        states[rule], lengths[rule] = track(path, a_side)
    return states, lengths


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, trajectories, RULES)
