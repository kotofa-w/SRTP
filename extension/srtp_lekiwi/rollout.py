"""Headless straight-push rollout from a local behavior-cloning checkpoint."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import time

import numpy as np

from .data import save_trajectory
from .evaluation import HandContactWindow, evaluate
from .pushing import HAND_BODIES, object_contacts, prepare_push_scene
from .simulation import Simulation


def rollout_checkpoint(checkpoint_path, output, *, duration=7.8,
                       target_distance=.05, lateral_tolerance=.02, contact_window_steps=None,
                       initial_object_y_offset_m=None):
    import torch

    from .learning import ACTION_NAMES, STATE_NAMES, make_model

    checkpoint_path = Path(checkpoint_path)
    with checkpoint_path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        stream.seek(0)
        checkpoint = torch.load(stream, map_location='cpu', weights_only=True)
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
        normalized = (state - checkpoint['state_mean']) / checkpoint['state_std']
        return (model(normalized) * checkpoint['action_std'] + checkpoint['action_mean']).numpy()

    return rollout(policy, output, source='bc-rollout', duration=duration,
                   target_distance=target_distance, lateral_tolerance=lateral_tolerance,
                   contact_window_steps=contact_window_steps,
                   initial_object_y_offset_m=initial_object_y_offset_m,
                   metadata={'checkpoint': str(checkpoint_path.resolve()),
                             'checkpoint_sha256': digest, 'device': 'cpu'})


def rollout(policy, output, *, source, duration=7.8, target_distance=.05,
            lateral_tolerance=.02, metadata=None, contact_window_steps=None,
            initial_object_y_offset_m=None):
    """Step a policy invoked with each fresh state and its zero-based frame index."""
    fps = 30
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
    sim = Simulation(output)
    initial_robot_contacts = prepare_push_scene(
        sim, object_y_offset_m=0. if initial_object_y_offset_m is None else initial_object_y_offset_m)
    initial = sim.get_observation()
    timestep = sim.model.opt.timestep
    steps_per_frame = max(1, round(1 / fps / timestep))
    rows = []
    body_contact_steps = Counter()
    hand_contact_steps = nonhand_contact_steps = 0
    first_hand_step = last_hand_step = longest_hand_gap = 0
    started = time.perf_counter()
    for frame in range(round(duration * fps)):
        observation = sim.get_observation()
        observation['timestamp'] -= initial['timestamp']
        applied = sim.send_action(policy(observation['state'], frame))
        rows.append((observation, applied))
        for tick in range(1, steps_per_frame + 1):
            sim.step(timestep)
            bodies = {name for _, name in object_contacts(sim)} - {'world'}
            body_contact_steps.update(bodies)
            in_contact = bool(bodies & HAND_BODIES)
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
            nonhand_contact_steps += bool(bodies - HAND_BODIES)
    elapsed = time.perf_counter() - started
    final = sim.get_observation()
    initial_xyz, final_xyz = initial['state'][9:12], final['state'][9:12]
    displacement = float(np.linalg.norm(final_xyz[:2] - initial_xyz[:2]))

    trajectory = output / 'trajectory.npz'
    save_trajectory(trajectory, rows, source=source, metadata=metadata)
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
            'first_hand_contact_s': first_hand_step * timestep if hand_contact_steps else None,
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
    if initial_object_y_offset_m is not None:
        result['initial_object_y_offset_m'] = float(initial_object_y_offset_m)
    if window is not None:
        result['physics']['hand_contact_window'] = window.report()
    with (output / 'rollout.json').open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + '\n')
    return result
