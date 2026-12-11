"""Slow the simulated walk for one frame when two positive learned cue signals are comparable."""
import json
from math import exp

from tools import fly_two_step
from tools.fly_fresh_clock import collect_observations
from tools.fly_motion_clock import track
from tools.odor_walk import DT, SEEDS as WALK_MASTERS, odor_values, walk_positions
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 2917463081, 'replication': 3029718463}
RULES = ('baseline', 'balanced_cues')


def seed_plan():
    roots = [PUBLIC]
    masters = list(WALK_MASTERS.values())
    for name in ('fly-fresh-clock', 'fly-two-step', 'fly-variance-restored', 'fly-port-pause', 'fly-local-odor'):
        root = PUBLIC.parent/name
        masters.extend(json.loads((root/'receipt.json').read_bytes())['master_seeds'].values())
        roots.append(root)
    return fly_two_step.seed_plan(SEEDS, masters, roots)


class CueClock:
    def __init__(self, values, a_side):
        self.value_a, self.value_b = values
        self.port_a = 0.60 * a_side
        self.slow_frames = 0

    def step_dt(self, x, y):
        a = self.value_a * exp(-2*((self.port_a-x)**2 + y*y))
        b = self.value_b * exp(-2*((-self.port_a-x)**2 + y*y))
        if min(a, b) > 0 and min(a, b) >= 0.5 * max(a, b):
            self.slow_frames += 1
            return DT/4
        return DT


def measure(memory, a_side, seed):
    clock = CueClock(odor_values(memory), a_side)
    baseline = walk_positions(memory, a_side, seed)
    candidate = walk_positions(memory, a_side, seed, dt_at_position=clock.step_dt)
    states, lengths = {}, {}
    for rule, path in zip(RULES, (baseline, candidate)):
        states[rule], lengths[rule] = track(path, a_side)
    return dict(states=states, path_length=lengths, slow_frames=clock.slow_frames)


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, measure, RULES, collect_observations)
