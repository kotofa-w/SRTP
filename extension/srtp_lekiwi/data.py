"""Local-only trajectories and LeRobot v3 dataset conversion."""
import json
from pathlib import Path

import numpy as np

from .tools import resolve_tool


def tool_marker(tool):
    """One non-pickled NPZ scalar; the five time-series arrays stay unchanged."""
    return json.dumps(resolve_tool(tool).to_dict(), sort_keys=True, allow_nan=False)


def trajectory_tool(info, archive=None):
    """Check provenance. Only an untagged legacy trajectory defaults to the claw."""
    if not isinstance(info, dict) or not isinstance(info.get('metadata', {}), dict):
        raise ValueError('Invalid trajectory metadata')
    metadata = info.get('metadata', {})
    if 'tool' in metadata and metadata['tool'] is None:
        raise ValueError('Invalid tool metadata')
    spec = resolve_tool(metadata.get('tool'))
    tool = spec.to_dict()
    if spec.needs_profile_hash and metadata.get('tool') != tool:
        raise ValueError('A configured end effector requires its canonical metadata')
    if archive is not None and 'srtp_tool_json' in archive:
        marker = archive['srtp_tool_json']
        if marker.shape != () or marker.dtype.kind != 'U':
            raise ValueError('Invalid NPZ tool marker')
        if metadata.get('tool') != tool or json.loads(marker.item()) != tool:
            raise ValueError('Missing or mismatched tool metadata for tagged NPZ')
    if not spec.supports_grasp and metadata.get('scene') == 'grasp':
        raise ValueError('The selected end effector does not support the grasp scene')
    for record in metadata.get('records', []):
        if trajectory_tool(record['original_metadata']) != tool:
            raise ValueError('Selected episodes have different tool specifications')
    return tool


def append_final_frame(rows, observation, action):
    """Keep interruption at a control boundary from duplicating its timestamp."""
    if rows and observation['timestamp'] == rows[-1][0]['timestamp']:
        rows[-1] = (observation, action)
    else:
        rows.append((observation, action))


def check_trajectory_path(path):
    path = Path(path)
    if path.suffix != '.npz':
        raise ValueError('Trajectory filename must end in .npz')
    for candidate in (path, path.with_suffix('.json')):
        if candidate.exists() or candidate.is_symlink():
            raise FileExistsError(candidate)
    return path


def save_trajectory(path, rows, *, source, metadata=None):
    from .simulation import STATE_NAMES, ACTION_NAMES

    path = check_trajectory_path(path)
    if not rows:
        raise ValueError('No frames recorded')
    metadata = dict(metadata or {})
    metadata['tool'] = trajectory_tool({'metadata': metadata})
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as output:
        np.savez_compressed(output, srtp_tool_json=tool_marker(metadata['tool']),
            states=np.asarray([r[0]['state'] for r in rows], dtype=np.float32),
            actions=np.asarray([r[1] for r in rows], dtype=np.float32),
            timestamps=np.asarray([r[0]['timestamp'] for r in rows]),
            episode_index=np.zeros(len(rows), dtype=np.int64),
            object_quat=np.asarray([r[0]['object_quat'] for r in rows], dtype=np.float32))
    with path.with_suffix('.json').open('x') as output:
        output.write(json.dumps({
            'source': source, 'frames':len(rows), 'state_names':STATE_NAMES,
            'action_names':ACTION_NAMES, 'robot':'upstream LeKiwi MuJoCo',
            'metadata': metadata}, indent=2)+'\n')


def collect_scripted(root, *, tool=None):
    from .pushing import push_demo
    tool = resolve_tool(tool).to_dict()
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    destination = check_trajectory_path(root/'demonstrations.npz')
    combined = {k:[] for k in ('states','actions','timestamps','episode_index','object_quat')}
    metrics = []
    for episode, speed in enumerate((.04, .045, .05)):
        result = push_demo(root/f'episode-{episode}', seed=episode, speed=speed, tool=tool)
        if resolve_tool(result.get('tool')).to_dict() != tool:
            raise ValueError(f'Scripted episode {episode} used a different tool')
        metrics.append(result)
        sidecar = Path(result['trajectory']).with_suffix('.json')
        with np.load(result['trajectory'], allow_pickle=False) as archive:
            if trajectory_tool(json.loads(sidecar.read_text(encoding='utf-8')), archive) != tool:
                raise ValueError(f'Scripted episode {episode} does not match the requested tool')
            for key in combined:
                values = archive[key]
                combined[key].append(np.full(len(values),episode,dtype=np.int64) if key=='episode_index' else values)
    with destination.open('xb') as output:
        np.savez_compressed(output, srtp_tool_json=tool_marker(tool),
                            **{k:np.concatenate(v) for k,v in combined.items()})
    with np.load(destination, allow_pickle=False) as archive:
        assert archive['states'].shape[1] == 15 and archive['actions'].shape[1] == 9
        assert len(np.unique(archive['episode_index'])) == 3
    result = {'source':'scripted','episodes':3,'frames':sum(m['frames'] for m in metrics),
              'metadata': {'tool': tool},
              'speeds_m_s':[.04,.045,.05], 'npz':str(destination),
              'minimum_push_m':min(m['horizontal_displacement_m'] for m in metrics),
              'scope':'fixed-pose scripted pipeline demonstration; not human demonstrations or generalization evidence'}
    with destination.with_suffix('.json').open('x', encoding='utf-8') as output:
        output.write(json.dumps(result,indent=2)+'\n')
    return result


def _episode_tasks(info, source, episodes):
    """Use the saved scene, not the current desk mode or the first selected record."""
    def describe(original, origin):
        scene = (original.get('metadata') or {}).get('scene')
        # Historical collect_scripted() files predate the scene field.
        if (scene is None and original.get('source') == 'scripted'
                and 'speeds_m_s' in original and 'minimum_push_m' in original):
            scene = 'push'
        task = {'push': 'simple simulated pushing', 'grasp': 'simple simulated grasping'}.get(
            scene, 'simulated manipulation (scene unspecified)')
        return f'{origin}: {task}; pipeline demonstration'

    records = (info.get('metadata') or {}).get('records')
    if records is None:
        return dict.fromkeys(episodes, describe(info, source))
    tasks = {record['episode_index']: describe(record['original_metadata'], record['source'])
             for record in records}
    if len(tasks) != len(records) or set(tasks) != set(episodes):
        raise ValueError('Selected metadata does not match trajectory episode indices')
    return tasks


def export_lerobot(npz_path, root, *, source=None):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from .simulation import STATE_NAMES, ACTION_NAMES
    root = Path(root)
    if root.exists() or root.is_symlink():
        raise FileExistsError(root)
    sidecar = Path(npz_path).with_suffix('.json')
    report = root.with_suffix('.json')
    roundtrip = root.with_name(root.name + '-roundtrip.npz')
    roundtrip_info = roundtrip.with_suffix('.json')
    for path in (report, roundtrip, roundtrip_info):
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    # Never create an export report where a future read would expect input metadata.
    if report == root or report.resolve() == sidecar.resolve():
        raise ValueError(f'Export report would conflict with dataset or input metadata: {report}')
    info = json.loads(sidecar.read_text(encoding='utf-8')) if sidecar.exists() else {}
    if source is None:
        source = info.get('source', 'unspecified')
    with np.load(npz_path, allow_pickle=False) as archive:
        tool = trajectory_tool(info, archive)
        arrays = {k: archive[k] for k in ('states','actions','timestamps','episode_index','object_quat')}
    episodes = np.unique(arrays['episode_index'])
    tasks = _episode_tasks(info, source, episodes)
    features = {
        'observation.state': {'dtype':'float32','shape':(15,), 'names':list(STATE_NAMES)},
        'action': {'dtype':'float32','shape':(9,), 'names':list(ACTION_NAMES)},
        'observation.object_quat': {'dtype':'float32','shape':(4,), 'names':['w','x','y','z']},
        'observation.sim_time': {'dtype':'float32','shape':(1,), 'names':['seconds']},
    }
    repo_id = 'local/srtp-lekiwi'
    dataset = LeRobotDataset.create(repo_id=repo_id, root=root, fps=30,
        robot_type='lekiwi_sim', features=features, use_videos=False)
    try:
        for episode in episodes:
            for index in np.flatnonzero(arrays['episode_index'] == episode):
                dataset.add_frame({
                    'observation.state':arrays['states'][index].astype(np.float32),
                    'action':arrays['actions'][index].astype(np.float32),
                    'observation.object_quat':arrays['object_quat'][index].astype(np.float32),
                    'observation.sim_time':np.array([arrays['timestamps'][index]], dtype=np.float32),
                    'task':tasks[episode],
                })
            dataset.save_episode()
    finally:
        dataset.finalize()
    tool_path = root / 'meta' / 'srtp_tool.json'
    tool_path.parent.mkdir(parents=True, exist_ok=True)
    with tool_path.open('x', encoding='utf-8') as output:
        output.write(json.dumps(tool, indent=2) + '\n')
    restored = LeRobotDataset(repo_id=repo_id, root=root, download_videos=False)
    restored_tool = json.loads(tool_path.read_text(encoding='utf-8'))
    if restored_tool != tool:
        raise ValueError('LeRobot tool readback differs from trajectory metadata')
    if len(restored) != len(arrays['states']):
        raise ValueError('LeRobot readback frame count differs from NPZ')
    states, actions = [], []
    for i in range(len(restored)):
        row = restored[i]
        if row.get('task') != tasks[arrays['episode_index'][i]]:
            raise ValueError(f'LeRobot task readback mismatch at frame {i}')
        states.append(row['observation.state'].numpy())
        actions.append(row['action'].numpy())
    states, actions = np.stack(states), np.stack(actions)
    np.testing.assert_allclose(states, arrays['states'], rtol=1e-6, atol=1e-6)
    np.testing.assert_allclose(actions, arrays['actions'], rtol=1e-6, atol=1e-6)
    with roundtrip_info.open('x', encoding='utf-8') as output:
        output.write(json.dumps({**info, 'source': source, 'metadata': {
            **{key: value for key, value in (info.get('metadata') or {}).items()
               if key != 'replay3d'}, 'tool': restored_tool}}, indent=2) + '\n')
    with roundtrip.open('xb') as output:
        np.savez_compressed(output, srtp_tool_json=tool_marker(restored_tool),
                            **{**arrays, 'states':states, 'actions':actions})
    result = {'root':str(root), 'frames':len(restored), 'episodes':len(episodes),
              'tool': restored_tool,
              'source':source, 'readback_matches':True, 'uploaded':False, 'roundtrip_npz':str(roundtrip)}
    with report.open('x', encoding='utf-8') as output:
        output.write(json.dumps(result, indent=2)+'\n')
    return result
