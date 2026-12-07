"""Mid-stride restore in FlyGym; the physics and locomotion controller come from FlyGym."""
import argparse
import copy
import csv
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import mujoco as mj
import numpy as np
from flygym import Simulation
from flygym.compose import FlatGroundWorld
from flygym.utils.math import Rotation3D
from flygym_demo.complex_terrain import (
    CPGController, LocomotionAction, PreprogrammedSteps, apply_locomotion_action,
    make_locomotion_fly, make_tripod_cpg_network,
)


STEP = 0.0001
SEEDS = (0, 1, 2, 3)
INTEGRATION = mj.mjtState.mjSTATE_INTEGRATION
ARMS = (("pose_reset", False, False), ("pose_cpg", False, True),
        ("physics_reset", True, False), ("physics_cpg", True, True))
WALK_MD5 = "ddf066d0a20ab9aac275bf3304baade0"


def ticks(seconds):
    return round(seconds / STEP)


def new_model():
    fly = make_locomotion_fly(name="nmf")
    world = FlatGroundWorld()
    world.add_fly(fly, [0, 0, 0.5], Rotation3D("quat", [1, 0, 0, 0]))
    sim = Simulation(world, timestep=STEP)
    return sim, fly.get_actuated_jointdofs_order("position")


def controller(seed, steps, order):
    return CPGController(make_tripod_cpg_network(STEP, seed=seed), steps, order)


class Foot:
    def __init__(self, model):
        self.tip = model.geom("nmf/lf_tarsus5").id
        self.floor = model.geom("ground_plane").id
        self.thorax = model.body("nmf/c_thorax").id
        self.force = np.zeros(6)

    def observe(self, sim):
        data = sim.mj_data
        contact = data.contact
        pairs = contact.geom
        indices = np.flatnonzero(((pairs[:, 0] == self.tip) & (pairs[:, 1] == self.floor)) |
                                 ((pairs[:, 1] == self.tip) & (pairs[:, 0] == self.floor)))
        point = np.zeros(2)
        load = 0.
        for i in indices:
            if contact.efc_address[i] < 0:
                continue
            mj.mj_contactForce(sim.mj_model, data, int(i), self.force)
            if self.force[0] > 0:
                point += self.force[0] * contact.pos[i, :2]
                load += self.force[0]
        if load:
            point /= load
        tip = data.geom_xpos[self.tip].copy()
        return tip, tip[2] - data.xpos[self.thorax, 2], point if load else None


def advance(sim, cpg, sensor):
    apply_locomotion_action(sim, "nmf", cpg.step())
    sim.step()
    sim.forward()  # Endpoint kinematics and forces must use the integrated qpos.
    return sensor.observe(sim)


def snapshot(sim, cpg, index):
    m, d = sim.mj_model, sim.mj_data
    state = np.empty(mj.mj_stateSize(m, INTEGRATION))
    mj.mj_getState(m, d, state, INTEGRATION)
    return dict(index=index, time=d.time, qpos=d.qpos.copy(), qvel=d.qvel.copy(),
                state=state, phase=cpg.cpg_network.curr_phases.copy(),
                amplitude=cpg.cpg_network.curr_magnitudes.copy())


def restore(template, snap, cpg, use_physics, use_cpg):
    sim = copy.copy(template)  # FlyGym lookup tables and the fixed model are read-only.
    sim.mj_data = mj.MjData(sim.mj_model)
    sim.reset()
    if use_physics:
        mj.mj_setState(sim.mj_model, sim.mj_data, snap["state"], INTEGRATION)
    else:
        sim.mj_data.time = snap["time"]
        sim.mj_data.qpos[:] = snap["qpos"]
        sim.mj_data.qvel[:] = snap["qvel"]
    if use_cpg:
        cpg.cpg_network.reset(snap["phase"], snap["amplitude"])
    return sim


def touchdown(observations):
    consecutive = 0
    for i, (_, _, point) in enumerate(observations):
        consecutive = consecutive + 1 if point is not None else 0
        if consecutive == ticks(.001):
            first = i - consecutive + 1
            return dict(ms=round((first + 1) * STEP * 1000, 6),
                        xy_mm=observations[first][2].tolist())
    return None


def peak_fractions(height):
    """Peak location between interpolated crossings of each trace's midrange."""
    height = np.asarray(height)
    threshold = (height.max() + height.min()) / 2
    above = height > threshold
    edges = np.diff(above.astype(int))
    def crossing(i):
        return i + (threshold - height[i]) / (height[i + 1] - height[i])
    peaks = []
    for i in np.flatnonzero(edges == 1):
        exits = np.flatnonzero(edges[i + 1:] == -1)
        if exits.size:
            j = i + 1 + exits[0]
            k = i + 1 + np.argmax(height[i + 1:j + 1])
            peaks.append(round(float((k - crossing(i)) / (crossing(j) - crossing(i))), 5))
    return peaks


def real_trace(path):
    if hashlib.md5(path.read_bytes()).hexdigest() != WALK_MD5:
        raise ValueError("Expected Dataverse file 10407643 in its original format")
    with path.open() as f:
        rows = list(csv.DictReader(f))
    frames = [int(r["frame_idx"]) for r in rows]
    if frames != list(range(29, 66)) or any(int(r["video_id"]) != 0 for r in rows):
        raise ValueError("Unexpected walking video or frame indices")
    return [float(r["LF-Claw_z"]) - float(r["Th_z"]) for r in rows]


def run_seed(seed):
    sim, order = new_model()
    steps = PreprogrammedSteps()
    cpg = controller(seed, steps, order)
    foot = Foot(sim.mj_model)
    sim.reset()
    neutral = LocomotionAction(steps.default_pose_by_dof_order(order), np.ones(6, dtype=bool))
    apply_locomotion_action(sim, "nmf", neutral)
    sim.warmup()
    observations, snapshots = [], []
    on = off = 0
    qualified = strict = False
    last_stable = None
    strict_count = 0
    for i in range(ticks(1.32)):
        obs = advance(sim, cpg, foot)
        observations.append(obs)
        if obs[2] is not None:
            on += 1
            off = 0
            if on >= ticks(.002):
                last_stable = i
        else:
            if off == 0:
                strict = on >= ticks(.002) and i >= ticks(.4)
                qualified = last_stable is not None and i - last_stable <= ticks(.020) and i >= ticks(.4)
            on = 0
            off += 1
            if off == ticks(.003) and i + 1 <= ticks(1.2):
                strict_count += int(strict)
                if qualified and len(snapshots) < 2:
                    snapshots.append(snapshot(sim, cpg, i))
                    last_stable = None
    height = [o[1] for o in observations[ticks(.4):ticks(1.2)]]
    cases = []
    for snap in snapshots:
        start = snap["index"] + 1
        ref = observations[start:start + ticks(.12)]
        landing = touchdown(ref)
        xyz = np.array([o[0] for o in ref])
        branches = {}
        example = None
        if seed == 0 and not cases:
            # Include the common split position and resolve the first millisecond.
            sample_at = np.r_[np.arange(10), np.arange(19, ticks(.045), 10)]
            split_z = round(float(observations[start - 1][0][2]), 8)
            example = {"ms": [0.] + ((sample_at + 1) * STEP * 1000).round(3).tolist(),
                       "reference": [split_z] + xyz[sample_at, 2].round(8).tolist()}
        for name, use_physics, use_cpg in ARMS:
            resumed_cpg = controller(seed, steps, order)
            resumed = restore(sim, snap, resumed_cpg, use_physics, use_cpg)
            seq = [advance(resumed, resumed_cpg, foot) for _ in ref]
            branch_landing = touchdown(seq)
            error = np.linalg.norm(xyz - np.array([o[0] for o in seq]), axis=1)
            if example is not None and name in ("pose_reset", "pose_cpg"):
                example[name] = [split_z] + [round(float(seq[j][0][2]), 8) for j in sample_at]
            if not np.isfinite(error).all():
                raise ValueError("Nonfinite trajectory")
            dt = distance = None
            if landing is not None and branch_landing is not None:
                dt = round(branch_landing["ms"] - landing["ms"], 6)
                distance = float(np.linalg.norm(np.subtract(branch_landing["xy_mm"], landing["xy_mm"])))
            branches[name] = dict(landing=branch_landing, time_delta_ms=dt,
                                  xy_error_mm=distance, max_trajectory_error_mm=float(max(error)))
        cases.append(dict(split_ms=round(start * STEP * 1000, 3), reference_landing=landing,
                          branches=branches))
        if example is not None:
            cases[-1]["foot_height_mm"] = example
    return dict(seed=seed, strict_eligible=strict_count, relative_height_peak_fractions=peak_fractions(height), cases=cases)


def run(path):
    results = [run_seed(seed) for seed in SEEDS]
    flat = [case for r in results for case in r["cases"]]
    summary = {}
    for name, _, _ in ARMS:
        rows = [case["branches"][name] for case in flat]
        paired = [r for r in rows if r["time_delta_ms"] is not None]
        summary[name] = dict(cases=len(rows), paired_landings=len(paired),
                             missing_landings=sum(r["landing"] is None for r in rows),
                             median_abs_delta_ms=float(np.median([abs(r["time_delta_ms"]) for r in paired])) if paired else None,
                             median_xy_error_mm=float(np.median([r["xy_error_mm"] for r in paired])) if paired else None,
                             max_trajectory_error_mm=max((r["max_trajectory_error_mm"] for r in rows), default=None))
    real_height = real_trace(path)
    return dict(versions={k:version(k) for k in ("flygym","mujoco","numpy","scipy")},
                step_ms=STEP * 1000, search_ms=[400, 1200], followup_ms=120, seeds=results,
                reference_missing=sum(c["reference_landing"] is None for c in flat), summary=summary,
                walking=dict(source_file=10407643, md5=WALK_MD5, frames=[29,65],
                             relative_height=real_height, relative_height_peak_fractions=peak_fractions(real_height)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("walking_csv", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.walking_csv), indent=2, allow_nan=False))
