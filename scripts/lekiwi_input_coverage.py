"""Read-only straight-push BC input check. No checkpoint, simulator or training."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np


def coverage(dataset, *, seed=0, y_offsets_mm=(-10., 0., 10.)):
    """Separate recorded starts from frame-weighted scaling of object world Y."""
    with Path(dataset).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        stream.seek(0)
        with np.load(stream, allow_pickle=False) as archive:
            states, actions = archive['states'], archive['actions']
            ids, times = archive['episode_index'], archive['timestamps']
    n = ids.size
    if (not n or states.shape != (n, 15) or actions.shape != (n, 9)
            or ids.shape != (n,) or times.shape != (n,)):
        raise ValueError('Expected nonempty states[N,15], actions[N,9], episode_index[N], timestamps[N]')
    if (any(a.dtype.kind not in 'fiu' or not np.isfinite(a).all() for a in (states, actions, ids, times))
            or not np.isfinite(y_offsets_mm).all()):
        raise ValueError('Expected finite real-valued inputs')
    with np.errstate(over='ignore'):
        states = states.astype(np.float32, copy=False)
        if not np.isfinite(states).all() or not np.isfinite(actions.astype(np.float32)).all():
            raise ValueError('states/actions overflow float32')
    episodes, starts, counts = np.unique(ids, return_index=True, return_counts=True)
    same = ids[1:] == ids[:-1]
    if (np.any(ids < 0) or not np.equal(ids, np.floor(ids)).all()
            or np.count_nonzero(~same) + 1 != len(episodes)
            or np.any(same & (times[1:] <= times[:-1]))):
        raise ValueError('Expected contiguous nonnegative integer episodes with increasing timestamps')

    # Mirror learning.train: split whole episodes, then fit normalization only on training frames.
    shuffled = np.random.default_rng(seed).permutation(episodes)
    held_out = shuffled[:max(1, len(shuffled) // 5)] if len(shuffled) >= 2 else shuffled[:0]
    validation = np.isin(ids, held_out)
    train_y = states[~validation, 10].astype(np.float64)
    std_mm = float(train_y.std()) * 1000
    scale_mm = max(std_mm, .001)  # clamp_min(1e-6) in metres
    initial_y = states[starts[~validation[starts]], 10].astype(np.float64) * 1000
    return {
        'dataset_sha256': digest, 'seed': seed,
        'train_episodes': np.setdiff1d(episodes, held_out).tolist(),
        'validation_episodes': held_out.tolist(),
        'train_frames': len(train_y), 'validation_frames': int(validation.sum()),
        'episode_starts': [
            {'episode_index': int(ep), 'frames': int(count),
             'split': 'validation' if validation[i] else 'train',
             'arm_deg': states[i, :6].tolist(), 'base_xy_m': states[i, 6:8].tolist(),
             'base_yaw_rad': float(states[i, 8]), 'object_xyz_m': states[i, 9:12].tolist(),
             'base_velocity_xy_m_s': states[i, 12:14].tolist(),
             'base_yaw_rate_deg_s': float(states[i, 14])}
            for ep, i, count in zip(episodes, starts, counts)
        ],
        'train_object_y': {
            'distinct_initial_values': len(np.unique(initial_y)),
            'initial_range_mm': [float(initial_y.min()), float(initial_y.max())],
            'frame_mean_mm': float(train_y.mean()) * 1000, 'frame_std_mm': std_mm,
            'normalization_scale_mm': scale_mm, 'scale_floor_used': std_mm < .001,
            'offsets': [{'delta_mm': dy, 'normalized_delta': dy / scale_mm} for dy in y_offsets_mm],
        },
        'scope': 'NumPy estimate using the BC training recipe, not checkpoint verification or rollout results.',
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', required=True, type=Path)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--y-offset-mm', type=float, nargs='+', default=(-10., 0., 10.),
                        help='signed world-Y shifts in mm; default: -10 0 10')
    args = parser.parse_args()
    print(json.dumps(coverage(args.dataset, seed=args.seed, y_offsets_mm=args.y_offset_mm),
                     indent=2, allow_nan=False))
