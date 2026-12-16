"""Export explicitly selected, reviewed single-episode records in their given order."""
import argparse
import hashlib
import json
from pathlib import Path
import re

import numpy as np

from .data import tool_marker, trajectory_tool
from .tools import resolve_tool


ARRAY_KEYS = ('states', 'actions', 'timestamps', 'episode_index', 'object_quat')
PRODUCTS = ('selected.npz', 'selected.json', 'batch.json', 'batch.tmp',
            'lerobot', 'lerobot.json', 'lerobot-roundtrip.npz', 'lerobot-roundtrip.json')


def read_json(path):
    with Path(path).open(encoding='utf-8') as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f'{path}: expected a JSON object')
    return value


def write_json(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n')


def validate_arrays(arrays, context):
    """Validate the existing state-only contract without accepting object arrays."""
    missing = set(ARRAY_KEYS) - arrays.keys()
    if missing:
        raise ValueError(f'{context}: missing NPZ arrays {sorted(missing)}')
    states = arrays['states']
    n = states.shape[0] if states.ndim else 0
    shapes = {'states': (n, 15), 'actions': (n, 9), 'timestamps': (n,),
              'episode_index': (n,), 'object_quat': (n, 4)}
    if n < 2:
        raise ValueError(f'{context}: each selected record needs at least two frames')
    for key, shape in shapes.items():
        value = arrays[key]
        if value.shape != shape:
            raise ValueError(f'{context}: {key} shape {value.shape}, expected {shape}')
        if value.dtype.kind not in 'fiu' or not np.isfinite(value).all():
            raise ValueError(f'{context}: {key} must contain finite real numbers')
    episodes = arrays['episode_index']
    if episodes.dtype.kind not in 'iu' or np.any(episodes < 0) or len(np.unique(episodes)) != 1:
        raise ValueError(f'{context}: selected record must contain exactly one nonnegative integer episode')
    times = arrays['timestamps'].astype(np.float64)
    if np.any(times < 0) or np.any(np.diff(times) <= 0):
        raise ValueError(f'{context}: local timestamps must be nonnegative and strictly increasing')
    # LeRobot stores these features as float32; reject overflow before writing anything.
    with np.errstate(over='ignore', invalid='ignore'):
        for key in ('states', 'actions', 'object_quat', 'timestamps'):
            if not np.isfinite(arrays[key].astype(np.float32)).all():
                raise ValueError(f'{context}: {key} overflows LeRobot float32 features')
    return n


def load_selection(selection):
    from .simulation import ACTION_NAMES, STATE_NAMES

    records = selection.get('records')
    if not isinstance(records, list) or not records:
        raise ValueError('Selection records must be a nonempty ordered list')
    session_id = selection.get('session_id')
    if session_id is not None and (not isinstance(session_id, str) or not session_id):
        raise ValueError('Selection session_id must be a nonempty string or null')
    combined = {key: [] for key in ARRAY_KEYS}
    provenance, ids, paths, offset = [], set(), set(), 0
    tool = None
    for episode, record in enumerate(records):
        context = f'Selection record {episode}'
        try:
            if not isinstance(record, dict):
                raise ValueError('expected a record object')
            for key in ('id', 'label', 'source', 'trajectory'):
                if not isinstance(record.get(key), str) or not record[key].strip():
                    raise ValueError(f'{key} must be a nonempty string')
            context += f' ({record["id"]})'
            trajectory = Path(record['trajectory'])
            if not trajectory.is_absolute() or trajectory.suffix != '.npz':
                raise ValueError('trajectory must be an absolute WSL NPZ path')
            trajectory = trajectory.resolve(strict=True)
            if record['id'] in ids or trajectory in paths:
                raise ValueError('duplicate record ID or trajectory')
            expected = record.get('sha256')
            if expected is not None and (not isinstance(expected, str)
                                         or not re.fullmatch(r'[0-9a-fA-F]{64}', expected)):
                raise ValueError('sha256 must be a 64-character hexadecimal digest')
            with trajectory.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
                if expected is not None and digest != expected.lower():
                    raise ValueError(f'trajectory SHA256 changed: expected {expected}, found {digest}')
                stream.seek(0)
                sidecar = read_json(trajectory.with_suffix('.json'))
                with np.load(stream, allow_pickle=False) as archive:
                    current_tool = trajectory_tool(sidecar, archive)
                    arrays = {key: archive[key] for key in ARRAY_KEYS}
            n = validate_arrays(arrays, context)
            if 'tool' in record and (record['tool'] is None
                                     or resolve_tool(record['tool']).to_dict() != current_tool):
                raise ValueError('Selection tool differs from the recorded tool')
            if tool is not None and tool != current_tool:
                raise ValueError('Cannot merge trajectories with different tool specifications')
            tool = current_tool
            if sidecar.get('source') != record['source']:
                raise ValueError('source differs between selection and original trajectory metadata')
            for key, names in (('state_names', STATE_NAMES), ('action_names', ACTION_NAMES)):
                if key in sidecar and sidecar[key] != list(names):
                    raise ValueError(f'original {key} does not match the current trajectory contract')
            if 'frames' in sidecar and sidecar['frames'] != n:
                raise ValueError('original metadata frame count differs from NPZ')
            if 'episodes' in sidecar and sidecar['episodes'] != 1:
                raise ValueError('original metadata does not describe exactly one episode')
            original_start = float(arrays['timestamps'][0])
            arrays['timestamps'] = arrays['timestamps'].astype(np.float64) - original_start
            arrays['episode_index'] = np.full(n, episode, dtype=np.int64)
            for key in ARRAY_KEYS:
                combined[key].append(arrays[key])
            provenance.append({
                'id': record['id'], 'label': record['label'], 'source': record['source'],
                'trajectory': str(trajectory), 'sha256': digest, 'original_metadata': sidecar,
                'selection_record': record, 'episode_index': episode,
                'frames': n, 'frame_start': offset, 'frame_stop': offset + n,
                'original_time_start': original_start,
                'duration_seconds': float(arrays['timestamps'][-1]),
            })
            ids.add(record['id'])
            paths.add(trajectory)
            offset += n
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ValueError(f'{context}: {exc}') from exc
    arrays = {key: np.concatenate(values) for key, values in combined.items()}
    sources = {record['source'] for record in provenance}
    return arrays, {
        'session_id': session_id, 'records': provenance, 'frames': offset, 'tool': tool,
        'episodes': len(provenance), 'source': next(iter(sources)) if len(sources) == 1 else 'mixed',
        'frame_boundary_convention': '[frame_start, frame_stop)',
    }


def verify_extra_features(root, arrays):
    """The reused exporter checks state/action; check remaining actual dataset features."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    dataset = LeRobotDataset(repo_id='local/srtp-lekiwi', root=root, download_videos=False)
    if len(dataset) != len(arrays['states']):
        raise ValueError('LeRobot readback frame count differs from selected NPZ')
    for index in range(len(dataset)):
        row = dataset[index]
        try:
            np.testing.assert_allclose(np.asarray(row['observation.object_quat']),
                                       arrays['object_quat'][index].astype(np.float32), rtol=1e-6, atol=1e-6)
            np.testing.assert_allclose(np.asarray(row['observation.sim_time']).reshape(-1),
                                       np.array([arrays['timestamps'][index]], dtype=np.float32),
                                       rtol=1e-6, atol=1e-6)
            np.testing.assert_array_equal(np.asarray(row['episode_index']).reshape(-1),
                                          [arrays['episode_index'][index]])
        except (AssertionError, KeyError) as exc:
            raise ValueError(f'LeRobot readback mismatch at merged frame {index}: {exc}') from exc


def export_batch(selection_path, output):
    from .data import export_lerobot
    from .simulation import ACTION_NAMES, STATE_NAMES

    output = Path(output).resolve(strict=True)
    if not output.is_dir():
        raise ValueError('Batch output must be a new, existing attempt directory')
    for name in PRODUCTS:
        if (output / name).exists():
            raise FileExistsError(f'Batch output already exists: {output / name}')
    selection_path = Path(selection_path).resolve(strict=True)
    arrays, batch = load_selection(read_json(selection_path))
    selected = output / 'selected.npz'
    with selected.open('xb') as stream:
        np.savez_compressed(stream, srtp_tool_json=tool_marker(batch['tool']), **arrays)
    with selected.open('rb') as stream:
        selected_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    batch.update(selection=str(selection_path), trajectory=str(selected),
                 sha256=selected_digest, status='merged', uploaded=False)
    write_json(selected.with_suffix('.json'), {
        'source': batch['source'], 'frames': batch['frames'], 'episodes': batch['episodes'],
        'state_names': STATE_NAMES, 'action_names': ACTION_NAMES,
        'metadata': {'session_id': batch['session_id'], 'batch': str(output / 'batch.json'),
                     'records': batch['records'], 'tool': batch['tool'],
                     'scope': 'Explicitly selected local input records; no policy-success claim.'},
    })
    write_json(output / 'batch.json', batch)
    try:
        result = export_lerobot(selected, output / 'lerobot', source=batch['source'])
        verify_extra_features(output / 'lerobot', arrays)
        batch.update(status='completed', export=result,
                     readback_features=['states', 'actions', 'object_quat', 'timestamps', 'episode_index', 'task'])
    except Exception as exc:
        batch.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        raise
    finally:
        # This attempt owns batch.json; replace only its own checkpoint, never input records.
        temporary = output / 'batch.tmp'
        write_json(temporary, batch)
        temporary.replace(output / 'batch.json')
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selection', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export_batch(args.selection, args.output), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
