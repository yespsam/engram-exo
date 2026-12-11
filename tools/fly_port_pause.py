"""Original fly walk with a symmetric, finite pause on visiting a long-absent port."""
from math import hypot

from tools import fly_two_step, fly_variance_restored
from tools.fly_fresh_clock import collect_observations
from tools.fly_motion_clock import track
from tools.odor_walk import STEPS, gaussian_steps, walk_positions
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 2468135729, 'replication': 2539174601}
RULES = ('baseline', 'port_pause')
PORTS = (-0.60, 0.60)


def seed_plan():
    old_masters = (*fly_two_step.OLD_MASTERS, *fly_two_step.SEEDS.values(),
                   *fly_variance_restored.SEEDS.values())
    old_roots = (*fly_two_step.OLD_ROOTS, PUBLIC.parent/'fly-two-step',
                 PUBLIC.parent/'fly-variance-restored')
    return fly_two_step.seed_plan(SEEDS, old_masters, old_roots)


class PortPause:
    def __init__(self):
        self.outside = [0, 0]
        self.remaining = 0
        self.frames = [0, 0]

    def hold(self, x, y):
        held = False
        for port, center in enumerate(PORTS):
            if hypot(x-center, y) > 0.25:
                self.outside[port] += 1
                continue
            if self.outside[port] >= 30:
                self.remaining = 45
            self.outside[port] = 0
            if self.remaining:
                self.remaining -= 1
                self.frames[port] += 1
                held = True
        return held


def port_walk(memory, a_side, steps, pause):
    moving = walk_positions(memory, a_side, None, steps=steps)
    x = y = 0.
    for _ in range(STEPS):
        if pause.hold(x, y):
            next(steps)  # The observation clock advances while position is held.
        else:
            x, y = next(moving)
        yield x, y


def measure(memory, a_side, seed):
    pause = PortPause()
    original = walk_positions(memory, a_side, seed)
    candidate = port_walk(memory, a_side, gaussian_steps(seed), pause)
    states, lengths = {}, {}
    for rule, path in zip(RULES, (original, candidate)):
        states[rule], lengths[rule] = track(path, a_side)
    return dict(states=states, path_length=lengths,
                pause_frames=dict(left=pause.frames[0], right=pause.frames[1]))


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, measure, RULES, collect_observations)
