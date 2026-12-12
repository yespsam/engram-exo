"""Carry local tangential heading while preserving the unsmoothed proposal length."""
import json
from math import exp, hypot, sqrt

from tools import fly_choice_seeds, fly_straight_bouts, fly_two_step
from tools.fly_motion_clock import track
from tools.odor_walk import DT, STEPS, SEEDS as ORIGINAL_SEEDS, gaussian_steps, odor_values
from tools.odor_walk_bouts import PUBLIC

SEEDS = {'initial': 4372650193, 'replication': 4529136871}
RULES = ('baseline', 'contour_heading', 'odor_adaptation', 'straight_bouts')
SIGMA = sqrt(2 * 0.08 * DT)
PRIOR_ROUNDS = (
    'fly-fresh-clock', 'fly-two-step', 'fly-variance-restored', 'fly-port-pause',
    'fly-local-odor', 'fly-balanced-cues', 'fly-step-inertia', 'fly-odor-adaptation',
    'fly-odor-adaptation-retest', 'fly-straight-bouts',
)


def seed_plan():
    """Check both new streams against the historical ledgers before running any walk."""
    roots = [PUBLIC, *(PUBLIC.parent / name for name in PRIOR_ROUNDS)]
    used = set(ORIGINAL_SEEDS.values())
    for root in roots[1:]:
        receipt = json.loads((root / 'receipt.json').read_bytes())
        used.update(receipt['master_seeds'].values())
    for batch in SEEDS:
        path = PUBLIC.parent / 'fly-walk-external' / (batch + '.json')
        prediction = json.loads(path.read_bytes())
        used.add(prediction['seed'])
        used.update(int(row['walk_seed']) for row in prediction['tracks'])
    if len(used) != 24 + 64:
        raise ValueError('Incomplete historical seed inventory')
    used.update((0, 1, 2, 3, 8124, 455378677))
    for batch in fly_choice_seeds.seeds().values():
        used.update(batch)
    return fly_two_step.seed_plan(SEEDS, used, roots)


def unit(x, y):
    length = hypot(x, y)
    return (x / length, y / length) if length else (0., 0.)


def carry(gradient, heading):
    """Choose the tangent aligned with the last realized step, without picking a tie."""
    gx, gy = gradient
    if not gx and not gy:
        return heading
    tx, ty = unit(-gy, gx)
    alignment = heading[0] * tx + heading[1] * ty
    if not alignment:
        return 0., 0.
    return (tx, ty) if alignment > 0 else (-tx, -ty)


def steer(proposal, tangent):
    ux, uy = proposal
    length = hypot(ux, uy)
    if not length or tangent == (0., 0.):
        return proposal
    ex, ey = unit(ux + SIGMA * tangent[0], uy + SIGMA * tangent[1])
    if not ex and not ey:
        return proposal
    return length * ex, length * ey


def contour_positions(memory, a_side, steps):
    ports = (0.60 * a_side, -0.60 * a_side)
    values = odor_values(memory)
    x = y = 0.
    heading = (0., 0.)
    for _ in range(STEPS):
        gx = gy = 0.
        for port, value in zip(ports, values):
            offset = port - x
            strength = value * exp(-2 * (offset * offset + y * y)) * 4
            gx += strength * offset
            gy -= strength * y
        nx, ny = next(steps)
        proposal = (0.55 * DT * gx + SIGMA * nx, 0.55 * DT * gy + SIGMA * ny)
        dx, dy = steer(proposal, carry((gx, gy), heading))
        qx, qy = x + dx, y + dy
        radius = max(1., hypot(qx, qy))
        px, py = qx / radius, qy / radius
        heading = unit(px - x, py - y)
        x, y = px, py
        yield x, y


def trajectories(memory, a_side, seed):
    # Keep all three paths from the previous lock. Only RULES[:2] enter the decision.
    states, lengths = fly_straight_bouts.trajectories(memory, a_side, seed)
    positions = contour_positions(memory, a_side, gaussian_steps(seed))
    states['contour_heading'], lengths['contour_heading'] = track(positions, a_side)
    return states, lengths


if __name__ == '__main__':
    fly_two_step.run_cli(__doc__, SEEDS, seed_plan, trajectories, RULES)
