"""Test five-frame, fixed-speed bouts against the original archived fly walk."""
import json
from math import exp, hypot, sqrt

from tools import fly_choice_seeds, fly_two_step
from tools.fly_motion_clock import track
from tools.odor_walk import DT, STEPS, SEEDS as WALK_MASTERS, gaussian_steps, odor_values, walk_positions
from tools.odor_walk_bouts import PUBLIC


SEEDS = {'initial': 4027836151, 'replication': 4189527067}
RULES = ('baseline', 'straight_bouts', 'odor_adaptation')
BOUT_FRAMES = 5
DISTANCE_PER_FRAME = 0.03


def seed_plan():
    roots = [PUBLIC]
    used = set(WALK_MASTERS.values())
    for name in ('fly-fresh-clock', 'fly-two-step', 'fly-variance-restored',
                 'fly-port-pause', 'fly-local-odor', 'fly-balanced-cues',
                 'fly-step-inertia', 'fly-odor-adaptation', 'fly-odor-adaptation-retest'):
        root = PUBLIC.parent / name
        receipt = json.loads((root / 'receipt.json').read_bytes())
        used.update(receipt['master_seeds'].values())
        roots.append(root)

    # The separately sealed predictions have one shared walk seed per pair.
    for batch in SEEDS:
        path = PUBLIC.parent / 'fly-walk-external' / (batch + '.json')
        prediction = json.loads(path.read_bytes())
        used.add(prediction['seed'])
        used.update(int(row['walk_seed']) for row in prediction['tracks'])
    used.update((0, 1, 2, 3, 8124, 455378677))  # Stride, odor codebook and public example.
    for batch in fly_choice_seeds.seeds().values():
        used.update(batch)
    return fly_two_step.seed_plan(SEEDS, used, roots)


def bout_positions(memory, a_side, steps):
    """Use only the current segment's first noise sample when choosing a heading."""
    ports = (0.60 * a_side, -0.60 * a_side)
    values = odor_values(memory)
    diffusion = sqrt(2 * 0.08 * DT)
    x = y = 0.
    for frame in range(STEPS):
        nx, ny = next(steps)
        if frame % BOUT_FRAMES == 0:
            gx = gy = 0.
            for port, value in zip(ports, values):
                offset = port - x
                strength = 4 * value * exp(-2 * (offset * offset + y * y))
                gx += strength * offset
                gy -= strength * y
            ux = 0.55 * DT * gx + diffusion * nx
            uy = 0.55 * DT * gy + diffusion * ny
            length = hypot(ux, uy)
            scale = DISTANCE_PER_FRAME / length if length else 0.
            dx, dy = ux * scale, uy * scale
        x += dx
        y += dy
        radius = max(1., hypot(x, y))
        x, y = x / radius, y / radius
        yield x, y


def trajectories(memory, a_side, seed):
    paths = {
        'baseline': walk_positions(memory, a_side, seed),
        'straight_bouts': bout_positions(memory, a_side, gaussian_steps(seed)),
        'odor_adaptation': walk_positions(memory, a_side, seed, step_inertia=True, odor_adaptation=True),
    }
    states, lengths = {}, {}
    for name, points in paths.items():
        states[name], lengths[name] = track(points, a_side)
    return states, lengths


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, trajectories, RULES)
