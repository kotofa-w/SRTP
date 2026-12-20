"""Scripted physical push with the selected tool and upstream wheel actuators."""
import argparse
import json
from pathlib import Path

import mujoco
import numpy as np

from .data import tool_marker
from .simulation import ACTION_NAMES, STATE_NAMES, Simulation
from .tools import ToolSpec

# Preserve the public claw constants for older scripts.
PUSH_POSE = np.array(ToolSpec().pose)
HAND_BODIES = ToolSpec().contact_bodies


def prepare_push_scene(sim, *, pose=None, object_y_offset_m=0.):
    """Initialize the shared push state, optionally translating the cube on world Y."""
    if not np.isfinite(object_y_offset_m):
        raise ValueError("Initial object Y offset must be finite")
    model, data = sim.model, sim.data
    sim.step(.5)
    pose = sim.tool.pose if pose is None else pose
    data.qpos[sim.arm_qpos] = np.radians(pose[:len(sim.arm_qpos)])
    data.qvel[:] = 0
    mujoco.mj_forward(model, data)
    tip = sim.tcp_pose()[:3, 3]
    object_qpos = model.jnt_qposadr[model.body_jntadr[sim.object]]
    data.qpos[object_qpos:object_qpos + 7] = [
        tip[0] + .13, tip[1] + object_y_offset_m, sim.object_start_z, 1., 0., 0., 0.]
    mujoco.mj_forward(model, data)
    initial_robot_contacts = [name for geom, name in object_contacts(sim)
                              if model.geom_bodyid[geom] != 0]
    if initial_robot_contacts:
        raise RuntimeError(f"Initial object overlaps robot: {initial_robot_contacts}")
    sim.send_action(np.r_[pose, 0., 0., 0.])
    return initial_robot_contacts


def object_contacts(sim):
    """Yield the geometry ID and body name for each contact with the object."""
    for contact in sim.data.contact:
        if sim.object_geom in (contact.geom1, contact.geom2):
            other = contact.geom2 if contact.geom1 == sim.object_geom else contact.geom1
            yield other, sim.model.body(sim.model.geom_bodyid[other]).name


def push_demo(run_dir, *, seed=0, duration=7., speed=.04, fps=30, on_frame=None, tool=None):
    """Generate one scripted episode; require real hand contact and >2cm travel.

    Only episode initialization sets joint/object qpos. During recording all motion
    is produced by wheel and arm actuators through Simulation.send_action/step.
    """
    if duration <= 0 or not 0 < speed <= .1 or fps <= 0:
        raise ValueError("Expected duration>0, 0<speed<=0.1 and fps>0")
    run_dir = Path(run_dir)
    if any((run_dir / name).exists() for name in ("trajectory.npz", "trajectory.json", "pushing_metrics.json")):
        raise FileExistsError("Choose a fresh run directory to preserve existing results")
    sim = Simulation(run_dir, tool=tool)
    contact_bodies = sim.tool.contact_bodies
    model, data = sim.model, sim.data
    initial_robot_contacts = prepare_push_scene(sim)

    initial = data.xpos[sim.object].copy()
    initial_time = data.time
    states, actions, timestamps, quaternions = [], [], [], []
    counts, geom_counts = {}, {}
    hand_contact_steps = 0
    physics_steps = 0
    # Hold, approach and push, then stop; no external forces or object resets.
    for seconds, vx in ((.3, 0.), (duration, speed), (.5, 0.)):
        action = np.r_[sim.tool.pose, vx, 0., 0.]
        for _ in range(max(1, round(seconds * fps))):
            sent = sim.send_action(action)
            observation = sim.get_observation()
            states.append(observation["state"])
            actions.append(sent)
            timestamps.append(observation["timestamp"] - initial_time)
            quaternions.append(observation["object_quat"])
            for _ in range(max(1, round(1 / fps / model.opt.timestep))):
                sim.step(model.opt.timestep)
                physics_steps += 1
                contacts = list(object_contacts(sim))
                if any(name in contact_bodies for _, name in contacts):
                    hand_contact_steps += 1
                for geom, name in contacts:
                    counts[name] = counts.get(name, 0) + 1
                    label = model.geom(geom).name or f"geom_{geom}:{name}"
                    geom_counts[label] = geom_counts.get(label, 0) + 1
            if on_frame is not None:
                on_frame(sim)
    final = sim.current_poses().xpos[sim.object].copy()
    displacement = float(np.linalg.norm(final[:2] - initial[:2]))
    nonhand_contacts = {name: count for name, count in counts.items()
                        if name not in contact_bodies and name != "world"}
    passed = hand_contact_steps > 0 and displacement > .02 and not nonhand_contacts
    with (run_dir / "trajectory.npz").open("xb") as output:
        np.savez_compressed(output, srtp_tool_json=tool_marker(sim.tool),
                            states=np.asarray(states), actions=np.asarray(actions),
                            timestamps=np.asarray(timestamps), episode_index=np.zeros(len(states), dtype=np.int64),
                            object_quat=np.asarray(quaternions))
    info = dict(source="scripted", frames=len(states), metadata=dict(tool=sim.tool.to_dict(), scene="push"))
    with (run_dir / "trajectory.json").open("x", encoding="utf-8") as output:
        json.dump(info, output, indent=2)
    result = {"policy": "scripted", "tool": sim.tool.to_dict(), "seed": seed, "passed": passed, "frames": len(states),
              "physics_steps": physics_steps, "hand_contact_steps": hand_contact_steps,
              "object_contact_counts_by_body": counts, "object_contact_counts_by_geom": geom_counts,
              "nonhand_robot_contacts": nonhand_contacts, "initial_robot_contacts": initial_robot_contacts,
              "object_initial_xyz": initial.tolist(), "object_final_xyz": final.tolist(),
              "horizontal_displacement_m": displacement, "minimum_displacement_m": .02,
              "duration_s": float(data.time - initial_time), "command_speed_m_s": speed,
              "state_names": list(STATE_NAMES), "action_names": list(ACTION_NAMES),
              "trajectory": str((run_dir / "trajectory.npz").resolve()),
              "object_qpos_changes_after_initialization": 0, "external_forces_applied": False}
    (run_dir / "pushing_metrics.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    if not passed:
        raise RuntimeError(f"Physical push failed; inspect {run_dir / 'pushing_metrics.json'}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    print(json.dumps(push_demo(args.run_dir, seed=args.seed), indent=2))


if __name__ == "__main__":
    main()
