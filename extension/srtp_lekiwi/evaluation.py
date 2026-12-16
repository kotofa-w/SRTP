"""Straight-push metrics. Only live physics observations establish contact."""
import hashlib
import json
from pathlib import Path

import numpy as np


class HandContactWindow:
    """Count contact on a preset, inclusive range of one-based physics steps."""

    def __init__(self, start_step, end_step):
        if (any(type(x) is not int for x in (start_step, end_step))
                or not 1 <= start_step <= end_step):
            raise ValueError('Expected integer physics steps 1 <= start_step <= end_step')
        self.start, self.end = start_step, end_step
        self.step = self.observed = self.contacts = self.gap = self.longest_gap = 0
        self.losses = 0

    def observe(self, in_contact):
        """Pass one boolean per step from rollout start, or None if missing."""
        if in_contact is not None and not isinstance(in_contact, (bool, np.bool_)):
            raise ValueError('Expected a boolean contact observation or None')
        self.step += 1
        if not self.start <= self.step <= self.end or in_contact is None:
            return
        self.observed += 1
        if in_contact:
            self.contacts += 1
            self.gap = 0
        else:
            if self.contacts and self.gap == 0:  # First absent step after in-window contact.
                self.losses += 1
            self.gap += 1
            self.longest_gap = max(self.longest_gap, self.gap)

    def report(self):
        size = self.end - self.start + 1
        reason = None
        if self.step < self.start:
            reason = 'not_reached'
        elif self.step < self.end:
            reason = 'truncated'
        elif self.observed != size:
            reason = 'missing_sample'
        complete = reason is None
        if not complete:
            status = 'unavailable'
        elif not self.contacts:
            status = 'no_contact'
        elif self.gap:
            status = 'terminal_loss'
        else:
            status = 'contact_at_end'
        return {
            'start_step': self.start, 'end_step': self.end, 'window_steps': size,
            'observed_steps': self.observed, 'status': status, 'unavailable_reason': reason,
            'contact_steps': self.contacts if complete else None,
            'contact_fraction': self.contacts / size if complete else None,
            'contact_loss_count': self.losses if complete else None,
            'longest_gap_steps': self.longest_gap if complete else None,
            'terminal_gap_steps': self.gap if complete else None,
        }


def evaluate(npz_path, output, *, target_distance=.05, lateral_tolerance=.02):
    """Report kinematics only; sampled positions cannot verify physical contact."""
    if not np.isfinite(target_distance) or target_distance <= 0:
        raise ValueError('target_distance must be finite and positive')
    if not np.isfinite(lateral_tolerance) or lateral_tolerance < 0:
        raise ValueError('lateral_tolerance must be finite and nonnegative')
    npz_path, output = Path(npz_path), Path(output)
    if output.exists():
        raise FileExistsError(output)
    from .data import trajectory_tool
    sidecar = npz_path.with_suffix('.json')
    info = json.loads(sidecar.read_text(encoding='utf-8')) if sidecar.exists() else {}
    with np.load(npz_path, allow_pickle=False) as archive:
        tool = trajectory_tool(info, archive)
        states = archive['states']
        actions = archive['actions']
        times = archive['timestamps']
        episodes = archive['episode_index']
    n = len(states)
    if (states.shape != (n, 15) or actions.shape != (n, 9)
            or times.shape != (n,) or episodes.shape != (n,) or n < 2):
        raise ValueError('Expected states[N,15], actions[N,9], timestamps[N], episode_index[N]')
    if not all(np.isfinite(a).all() for a in (states, actions, times, episodes)):
        raise ValueError('Trajectory contains nonfinite values')
    if episodes.dtype.kind not in 'iu' or np.any(episodes < 0):
        raise ValueError('episode_index must contain nonnegative integers')
    results = []
    for episode in np.unique(episodes):
        indexes = np.flatnonzero(episodes == episode)
        if len(indexes) < 2 or np.any(np.diff(indexes) != 1):
            raise ValueError('Each episode must be contiguous and have at least two frames')
        t = times[indexes].astype(np.float64)
        if np.any(np.diff(t) <= 0):
            raise ValueError('Timestamps must strictly increase within each episode')
        xy = states[indexes, 9:11].astype(np.float64)
        relative = xy - xy[0]
        delta = np.diff(xy, axis=0)
        path = float(np.linalg.norm(delta, axis=1).sum())
        displacement = float(np.linalg.norm(relative[-1]))
        progress = float(relative[-1, 0])
        max_lateral = float(np.abs(relative[:, 1]).max())
        results.append({
            'episode_index': int(episode), 'frames': len(indexes),
            'sampled_duration_s': float(t[-1] - t[0]),
            'object_initial_xy_m': xy[0].tolist(), 'object_final_xy_m': xy[-1].tolist(),
            'forward_progress_m': progress,
            'final_lateral_offset_m': float(relative[-1, 1]),
            'max_abs_lateral_offset_m': max_lateral,
            'horizontal_displacement_m': displacement, 'sampled_path_length_m': path,
            'sampled_backward_travel_m': float(np.maximum(-delta[:, 0], 0).sum()),
            'mean_sampled_speed_m_s': path / float(t[-1] - t[0]),
            'straightness_ratio': displacement / path if path > 0 else None,
            'planar_target_met': progress >= target_distance and max_lateral <= lateral_tolerance,
        })
    source = info.get('source', 'unspecified')
    with npz_path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    report = {
        'protocol': 'straight-push-world-x-v1', 'dataset': str(npz_path.resolve()),
        'dataset_sha256': digest, 'source': source, 'tool': tool,
        'target_distance_m': target_distance, 'lateral_tolerance_m': lateral_tolerance,
        'episodes': results, 'episode_count': len(results), 'frames': n,
        'planar_target_count': sum(r['planar_target_met'] for r in results),
        'physical_contact_verified': None,
        'scope': 'Sampled planar kinematics only; no contact, force, policy success or generalization claim.',
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(report, indent=2, allow_nan=False) + '\n')
    return report
