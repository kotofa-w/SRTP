"""Headless straight-push rollout from a local behavior-cloning checkpoint."""
from collections import Counter, deque
import hashlib
import json
from pathlib import Path
import time

import numpy as np

from .data import save_trajectory
from .evaluation import HandContactWindow, evaluate
from .pushing import object_contacts, prepare_push_scene
from .replay3d import snapshot_pose, write_pose_replay
from .tools import ToolSpec, resolve_tool
from .simulation import Simulation


def assist_forward(state, action):
    """Use the slowest aligned demonstration speed for straight world-X pushes."""
    if abs(state[10] - state[7]) < .003 and action[6] < .044:
        action = action.copy()
        action[6] = .044
    return action


def estimate_tcp_y(state, tool=ToolSpec()):
    """Project nominal TCP reach onto world Y for the fixed push pose."""
    return state[7] + tool.reach_m * np.sin(state[8])


# Historical callers use this name for the same calibrated TCP estimate.
estimate_jaw_y = estimate_tcp_y


def align_push(state, action, tip_y, remaining):
    """Assist a world-X push using TCP position and base heading."""
    error = state[10] - tip_y
    yaw_deg = np.degrees(state[8])
    command = action.copy()
    command[8] = np.clip(-4 * yaw_deg, -20., 20.)
    command[7] = np.clip(4 * error, -.06, .06)
    if abs(error) >= .003 or abs(yaw_deg) >= 1.:
        command[6] = .012
    elif remaining <= .010:
        command[6] = .030
    else:
        command[6] = np.clip(action[6], .048, .056)
    return command


def rollout_checkpoint(checkpoint_path, output, *, duration=7.8,
                       target_distance=.05, lateral_tolerance=.02, contact_window_steps=None,
                       initial_object_y_offset_m=None, auto_stop=True, forward_assist=False,
                       alignment_assist=False, estimated_alignment=False,
                       unload_stop=False, control_observer=None, filtered_stop=False, tool=None,
                       record_3d=False):
    if sum((alignment_assist, forward_assist, estimated_alignment)) > 1:
        raise ValueError('Choose only one push assist')
    if forward_assist and not auto_stop:
        raise ValueError('Forward assist requires automatic stopping')
    import torch

    from .learning import ACTION_NAMES, STATE_NAMES, make_model, normalize_state

    checkpoint_path = Path(checkpoint_path)
    with checkpoint_path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        stream.seek(0)
        checkpoint = torch.load(stream, map_location='cpu', weights_only=True)
    if 'tool' in checkpoint and checkpoint['tool'] is None:
        raise ValueError('Invalid checkpoint tool')
    trained_tool = resolve_tool(checkpoint.get('tool'))
    if tool is not None and resolve_tool(tool) != trained_tool:
        raise ValueError('Checkpoint and requested tool differ')
    if checkpoint['state_names'] != STATE_NAMES or checkpoint['action_names'] != ACTION_NAMES:
        raise ValueError('Checkpoint state and action feature names do not match the BC pipeline')
    for name, size in (('state_mean', 15), ('state_std', 15), ('action_mean', 9), ('action_std', 9)):
        values = checkpoint[name]
        if (not isinstance(values, torch.Tensor) or values.shape != (size,)
                or not torch.isfinite(values).all()
                or (name.endswith('_std') and not torch.all(values > 0))):
            raise ValueError(f'Invalid checkpoint normalization: {name}')
    model = make_model(checkpoint['width']).eval()
    model.load_state_dict(checkpoint['state_dict'])

    @torch.inference_mode()
    def policy(state, _frame):
        state = torch.as_tensor(state, dtype=torch.float32)
        normalized = normalize_state(state, checkpoint)
        action = (model(normalized) * checkpoint['action_std'] + checkpoint['action_mean']).numpy()
        return assist_forward(state, action) if forward_assist else action

    return rollout(policy, output, source='bc-rollout', duration=duration, tool=trained_tool,
                   unload_stop=unload_stop, control_observer=control_observer,
                   filtered_stop=filtered_stop,
                   alignment_assist=alignment_assist, estimated_alignment=estimated_alignment,
                   auto_stop=auto_stop,
                   target_distance=target_distance, lateral_tolerance=lateral_tolerance,
                   contact_window_steps=contact_window_steps,
                   initial_object_y_offset_m=initial_object_y_offset_m, record_3d=record_3d,
                   metadata={**({'forward_assist': True} if forward_assist else {}),
                             'checkpoint': str(checkpoint_path.resolve()),
                             'checkpoint_sha256': digest, 'device': 'cpu'})


class PushProgressFilter:
    """Estimate displacement for the straight-push scene's stationary approach."""

    def __init__(self):
        self.approach = []
        self.active = False
        self.recent = deque(maxlen=3)
        self.hits = 0

    def update(self, x, target):
        if len(self.approach) < 30:
            self.approach.append(x)
            if len(self.approach) == 30:
                # Avoid adding decision latency to stable observations.
                self.active = np.std(self.approach) >= .0001
                self.origin = np.mean(self.approach)
        self.recent.append(x)
        if not self.active:
            remaining = target - (x - self.approach[0])
            return remaining, len(self.approach) == 30 and remaining <= 0
        remaining = target - (sum(self.recent) / len(self.recent) - self.origin)
        self.hits = self.hits + 1 if remaining <= 0 else 0
        return remaining, self.hits >= 2


def stop_report(rows, final, trigger, target_distance):
    """Check actual motion over the final ten complete control intervals."""
    tail = np.array([obs['state'] for obs, _ in rows[-10:]] + [final['state']])
    base_motion = float(np.linalg.norm(tail[:, 6:8] - tail[0, 6:8], axis=1).max())
    cube_motion = float(np.linalg.norm(tail[:, 9:11] - tail[0, 9:11], axis=1).max())
    yaw_span = float(np.degrees(np.ptp(np.unwrap(tail[:, 8]))))
    progress = tail[-1, 9] - rows[0][0]['state'][9]
    peak = max(progress, max(obs['state'][9] for obs, _ in rows) - rows[0][0]['state'][9])
    settled = (trigger is not None and trigger <= len(rows) - 10
               and max(base_motion, cube_motion) <= .0005 and yaw_span <= .1)
    return dict(trigger_frame=trigger, trigger_s=rows[trigger][0]['timestamp'] if trigger is not None else None,
                final_progress_m=float(progress), max_overshoot_m=float(max(0., peak - target_distance)),
                tail_base_motion_m=base_motion, tail_cube_motion_m=cube_motion, tail_yaw_span_deg=yaw_span,
                settled=settled, stopped_on_target=bool(settled and target_distance <= progress
                                                        and peak <= target_distance + .005))


def rollout(policy, output, *, source, duration=7.8, target_distance=.05,
            lateral_tolerance=.02, metadata=None, contact_window_steps=None,
            initial_object_y_offset_m=None, auto_stop=False, alignment_assist=False,
            estimated_alignment=False, unload_stop=False, control_observer=None,
            filtered_stop=False, tool=None, record_3d=False):
    """Step a policy invoked with each fresh state and its zero-based frame index."""
    fps = 30
    tool = resolve_tool(tool)
    unload = tool.control.unload
    if unload_stop and unload is None:
        raise ValueError('Stop unloading requires a configured strategy (currently only for the claw)')
    if filtered_stop and not unload_stop:
        raise ValueError('Filtered stop requires stop unloading')
    if unload_stop and not estimated_alignment:
        raise ValueError('Stop unloading requires estimated alignment')
    if control_observer is not None and not estimated_alignment:
        raise ValueError('Control observation experiments require estimated alignment')
    if alignment_assist and estimated_alignment:
        raise ValueError('Choose only one push assist')
    if (alignment_assist or estimated_alignment) and not auto_stop:
        raise ValueError('Alignment assist requires automatic stopping')
    if not np.isfinite(duration) or duration <= 0 or round(duration * fps) < 2:
        raise ValueError('Duration must be finite and cover at least two 30 Hz samples')
    if not np.isfinite(target_distance) or target_distance <= 0:
        raise ValueError('target_distance must be finite and positive')
    if not np.isfinite(lateral_tolerance) or lateral_tolerance < 0:
        raise ValueError('lateral_tolerance must be finite and nonnegative')
    window = HandContactWindow(*contact_window_steps) if contact_window_steps is not None else None
    if initial_object_y_offset_m is not None and not np.isfinite(initial_object_y_offset_m):
        raise ValueError("Initial object Y offset must be finite")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    sim = Simulation(output, tool=tool)
    contact_bodies = tool.contact_bodies
    metadata = dict(metadata or {}, tool=tool.to_dict(),
                    pose_timing="recorded at qpos time; controller retains previous solver pose after frame 0")
    initial_robot_contacts = prepare_push_scene(
        sim, object_y_offset_m=0. if initial_object_y_offset_m is None else initial_object_y_offset_m)
    initial = sim.get_observation()
    timestep = sim.model.opt.timestep
    steps_per_frame = max(1, round(1 / fps / timestep))
    rows = []
    poses = [] if record_3d else None
    body_contact_steps = Counter()
    hand_contact_steps = nonhand_contact_steps = 0
    first_hand_step = last_hand_step = longest_hand_gap = 0
    trigger = hold = None
    if auto_stop:
        metadata = dict(metadata or {}, auto_stop=True, target_distance_m=target_distance)
    if alignment_assist:
        metadata['alignment_assist'] = True
    if estimated_alignment:
        metadata['estimated_alignment'] = True
    if unload_stop:
        metadata['unload_stop'] = True
        relief = 0.
    if filtered_stop:
        metadata['filtered_stop'] = True
        progress_filter = PushProgressFilter()
    if control_observer is not None:
        metadata['modified_control_observations'] = True
    started = time.perf_counter()
    for frame in range(round(duration * fps)):
        # Preserve the frozen controller input; record poses aligned to the saved qpos.
        state = sim.get_observation(pose_data=sim.data)['state']
        if control_observer is not None:
            state = np.asarray(control_observer(state.copy(), frame))
            if state.shape != (15,) or not np.isfinite(state).all():
                raise ValueError('Expected a finite 15-value control observation')
        if filtered_stop:
            remaining, reached = progress_filter.update(state[9], target_distance)
        else:
            if frame == 0:
                start_x = state[9]
            remaining = target_distance - (state[9] - start_x)
            reached = remaining <= 0
        if auto_stop and trigger is None and reached:
            # Latch the previous arm targets even if the cube subsequently rebounds.
            trigger = frame
            hold = np.r_[sim.action[:6], 0., 0., 0.]
        action = hold if hold is not None else policy(state, frame)
        if unload_stop and hold is not None:
            # Ramp from the latched arm pose without accumulating joint offsets.
            demand = np.clip((-remaining - unload.start_overshoot_m) / unload.ramp_span_m, 0., 1.)
            relief = max(relief, min(relief + unload.max_frame_gain, demand))
            action = hold.copy()
            for slot, degrees in unload.joint_offsets_deg:
                action[slot] += degrees * relief
        if (alignment_assist or estimated_alignment) and hold is None:
            tip_y = estimate_tcp_y(state, tool) if estimated_alignment else sim.tcp_pose(data=sim.data)[1, 3]
            action = align_push(state, action, tip_y, remaining)
        applied = sim.send_action(action)
        recorded = sim.get_observation()
        recorded['timestamp'] -= initial['timestamp']
        rows.append((recorded, applied))
        if poses is not None:
            poses.append(snapshot_pose(sim.data))
        for tick in range(1, steps_per_frame + 1):
            sim.step(timestep)
            bodies = {name for _, name in object_contacts(sim)} - {'world'}
            body_contact_steps.update(bodies)
            in_contact = bool(bodies & contact_bodies)
            if window is not None:
                window.observe(in_contact)
            if in_contact:
                step = frame * steps_per_frame + tick
                hand_contact_steps += 1
                if first_hand_step == 0:
                    first_hand_step = step
                else:
                    longest_hand_gap = max(longest_hand_gap, step - last_hand_step - 1)
                last_hand_step = step
            nonhand_contact_steps += bool(bodies - contact_bodies)
    elapsed = time.perf_counter() - started
    final = sim.get_observation()
    initial_xyz, final_xyz = initial['state'][9:12], final['state'][9:12]
    displacement = float(np.linalg.norm(final_xyz[:2] - initial_xyz[:2]))

    trajectory = output / 'trajectory.npz'
    if poses is not None:
        metadata['scene'] = 'push'
    save_trajectory(trajectory, rows, source=source, metadata=metadata)
    if poses is not None:
        # Reuse the same model/material export as the actual native viewport.
        import tempfile
        from types import SimpleNamespace
        import mujoco
        from .desktop_source import export_model

        with tempfile.TemporaryDirectory(dir=output) as folder:
            model = sim.model
            portable = dict(version=mujoco.__version__, mode='push', tool=tool.to_dict(),
                            nq=model.nq, nv=model.nv, na=model.na,
                            joints=[mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, i)
                                    for i in range(model.njnt)],
                            files=export_model(SimpleNamespace(sim=sim), Path(folder)))
            metadata['replay3d'] = write_pose_replay(trajectory, poses, folder, portable)
    evaluation = evaluate(trajectory, output / 'evaluation.json',
                          target_distance=target_distance, lateral_tolerance=lateral_tolerance)
    result = {
        'source': source,
        'metadata': metadata or {},
        'frames': len(rows),
        'physics_steps': len(rows) * steps_per_frame,
        'physics_timestep_s': timestep,
        'simulation_duration_s': final['timestamp'] - initial['timestamp'],
        'control_loop_wall_s': elapsed,
        'planar_criteria': {'target_distance_m': target_distance, 'lateral_tolerance_m': lateral_tolerance},
        'planar': evaluation['episodes'][0],
        'physics': {
            'object_initial_xyz_m': initial_xyz.tolist(),
            'object_final_xyz_m': final_xyz.tolist(),
            'initial_robot_contacts': initial_robot_contacts,
            'hand_contact_steps': hand_contact_steps,
            # First-to-last contact spans both endpoint steps and excludes approach and retreat.
            # Contact step indices are one-based, the solve occurs at the start of each step.
            'first_hand_contact_s': (first_hand_step - 1) * timestep if hand_contact_steps else None,
            'hand_contact_fraction_in_span': (
                hand_contact_steps / (last_hand_step - first_hand_step + 1) if hand_contact_steps else None),
            'longest_hand_contact_gap_in_span_s': longest_hand_gap * timestep if hand_contact_steps else None,
            'nonhand_robot_contact_steps': nonhand_contact_steps,
            'object_contact_steps_by_robot_body': dict(sorted(body_contact_steps.items())),
            'final_horizontal_displacement_m': displacement,
            'minimum_displacement_m': .02,
            'physical_push_verified': hand_contact_steps > 0 and displacement > .02 and not nonhand_contact_steps,
            'object_qpos_changes_after_initialization': 0,
            'external_forces_applied': False,
        },
    }
    if auto_stop:
        stop = stop_report(rows, final, trigger, target_distance)
        if filtered_stop:
            stop['filter_active'] = bool(progress_filter.active)
        stop['task_passed'] = bool(stop['stopped_on_target'] and result['planar']['planar_target_met']
                                   and result['physics']['physical_push_verified'] and not initial_robot_contacts
                                   and abs(final_xyz[1] - initial_xyz[1]) <= lateral_tolerance)
        result['auto_stop'] = stop
    if initial_object_y_offset_m is not None:
        result['initial_object_y_offset_m'] = float(initial_object_y_offset_m)
    if window is not None:
        result['physics']['hand_contact_window'] = window.report()
    with (output / 'rollout.json').open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + '\n')
    return result
