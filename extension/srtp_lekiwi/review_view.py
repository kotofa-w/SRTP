"""Export one recorded episode as an offline Rerun state replay.

This is a view of measured arrays, not a reconstruction of full robot poses
and not another physics rollout. No Rerun server or renderer is started.
"""
import argparse
import json
import os
from pathlib import Path
import tempfile

import numpy as np
import rerun as rr
import rerun.blueprint as rrb

from .simulation import ACTION_NAMES, STATE_NAMES
from .data import trajectory_tool
from .replay_labels import web_groups


def export_replay(dataset: Path, output: Path):
    sidecar = dataset.with_suffix('.json')
    info = json.loads(sidecar.read_text(encoding='utf-8')) if sidecar.exists() else {}
    with np.load(dataset, allow_pickle=False) as archive:
        tool = trajectory_tool(info, archive)
        states = np.asarray(archive['states'], dtype=float)
        actions = np.asarray(archive['actions'], dtype=float)
        timestamps = np.asarray(archive['timestamps'], dtype=float)
        episodes = np.asarray(archive['episode_index']) if 'episode_index' in archive else None
    frames = len(states)
    if frames == 0 or states.shape != (frames, len(STATE_NAMES)):
        raise ValueError('Expected a nonempty states array with 15 columns')
    if actions.shape != (frames, len(ACTION_NAMES)) or timestamps.shape != (frames,):
        raise ValueError('Expected matching actions (N, 9) and timestamps (N,)')
    if not all(np.isfinite(array).all() for array in (states, actions, timestamps)):
        raise ValueError('State replay requires finite state, action and timestamp values')
    if np.any(np.diff(timestamps) < 0):
        raise ValueError('Episode timestamps must not decrease')
    if episodes is not None and (episodes.shape != (frames,) or len(np.unique(episodes)) != 1):
        raise ValueError('Select one episode before exporting its state replay')
    elapsed = timestamps - timestamps[0]
    # Rerun's 2D canvas has screen-down Y; project world XY with Y pointing up.
    base_xy = states[:, 6:8] * [1, -1]
    object_xy = states[:, 9:11] * [1, -1]
    points = np.concatenate((base_xy, object_xy))
    lower, upper = points.min(axis=0) - .16, points.max(axis=0) + .16
    metadata = {
        'tool': tool,
        'frames': frames, 'duration_s': float(elapsed[-1]),
        'replay_kind': 'recorded_state_topdown', 'source': str(dataset.resolve()),
        'episode_index': int(episodes[0]) if episodes is not None else None,
        'state_names': list(STATE_NAMES), 'action_names': list(ACTION_NAMES),
        'full_3d_reconstruction': False,
    }
    output.mkdir(parents=True, exist_ok=True)
    destinations = [output / 'replay.rrd', output / 'replay.json', output / 'replay-signals.json']
    if any(path.exists() for path in destinations):
        raise FileExistsError('Replay outputs already exist; choose a new output directory')
    blueprint = rrb.Horizontal(
        rrb.Spatial2DView(
            origin='topdown', name='Top view (m)',
            visual_bounds=rrb.VisualBounds2D(
                x_range=[lower[0], upper[0]], y_range=[lower[1], upper[1]],
            ),
        ),
        rrb.Tabs(
            rrb.TimeSeriesView(origin='signals/state/arm', name='Joints (deg)'),
            rrb.TimeSeriesView(origin='signals/state/scene', name='Scene'),
            rrb.TimeSeriesView(origin='signals/state/velocity', name='Velocity'),
            rrb.TimeSeriesView(origin='signals/action', name='Actions'),
        ),
    )
    with tempfile.TemporaryDirectory(prefix='.replay-', dir=output) as temporary:
        recording = rr.RecordingStream('srtp-lekiwi-state-replay')
        rrd = Path(temporary) / 'replay.rrd'
        try:
            recording.save(rrd, default_blueprint=rrb.Blueprint(
                blueprint, rrb.TimePanel(timeline='elapsed_s', expanded=True)))
            for name, positions, color in (
                ('base', base_xy, [60, 160, 255]),
                ('object', object_xy, [245, 90, 70]),
            ):
                if frames > 1:
                    recording.log(f'topdown/paths/{name}', rr.LineStrips2D(
                        [positions], colors=[*color, 100], radii=.002), static=True)
            for frame, seconds in enumerate(elapsed):
                recording.set_time('elapsed_s', duration=float(seconds))
                recording.set_time('frame', sequence=frame)
                recording.log('topdown/base', rr.Points2D(
                    [base_xy[frame]], colors=[60, 160, 255], radii=.025,
                    labels=['Base'], show_labels=True))
                yaw = states[frame, 8]
                recording.log('topdown/heading', rr.Arrows2D(
                    origins=[base_xy[frame]], vectors=[[.12 * np.cos(yaw), -.12 * np.sin(yaw)]],
                    colors=[60, 160, 255], radii=.005))
                recording.log('topdown/object', rr.Points2D(
                    [object_xy[frame]], colors=[245, 90, 70], radii=.02,
                    labels=['Object'], show_labels=True))
                for column, name in enumerate(STATE_NAMES):
                    group = 'arm' if column < 6 else 'scene' if column < 12 else 'velocity'
                    recording.log(f'signals/state/{group}/{name}', rr.Scalars(states[frame, column]))
                for column, name in enumerate(ACTION_NAMES):
                    recording.log(f'signals/action/{name}', rr.Scalars(actions[frame, column]))
            recording.flush(timeout_sec=10)
        finally:
            recording.disconnect()
        manifest = Path(temporary) / 'replay.json'
        manifest.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        # Same-filesystem hard links publish completed files without overwriting
        # an existing export, even if another process exported concurrently.
        # The browser-native player uses the same unrounded samples as the RRD.
        signal_path = Path(temporary) / 'replay-signals.json'
        with signal_path.open('w', encoding='utf-8') as stream:
            json.dump({'version': 1, 'tool': tool, 'elapsed_s': elapsed.tolist(),
                       'states': states.tolist(), 'actions': actions.tolist(),
                       'groups': web_groups(STATE_NAMES, ACTION_NAMES)}, stream,
                      ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        os.link(rrd, destinations[0])
        os.link(manifest, destinations[1])
        os.link(signal_path, destinations[2])
    return metadata


def main():
    parser = argparse.ArgumentParser(description='Export a recorded episode as an offline state replay')
    parser.add_argument('--dataset', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    try:
        metadata = export_replay(args.dataset, args.output)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f'{error}\n')
    print(json.dumps(metadata, ensure_ascii=False))


if __name__ == '__main__':
    main()
