"""Export explicitly selected, reviewed single-episode records in their given order."""
import argparse
import hashlib
import io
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
    digests = set()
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
            with io.BytesIO(trajectory.read_bytes()) as stream:
                digest = hashlib.sha256(stream.getbuffer()).hexdigest()
                if digest in digests:
                    raise ValueError('duplicate trajectory content')
                digests.add(digest)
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


def supervision_mask(arrays, records, info):
    """Exclude runner-generated stops by provenance, never by action magnitude."""
    n = len(arrays['states'])
    eligible = np.ones(n, dtype=bool)
    if records is None:
        records = [dict(frame_start=0, frame_stop=n, original_metadata=info)]
    for record in records:
        meta = record['original_metadata'].get('metadata', {})
        end = record['frame_stop']
        if meta.get('protocol') == 'continuous-push-t1-t6-v1':
            # push_tasks stores settling commands and then a final observation.
            count = meta.get('settle_frames')
            if type(count) is not int or count < 1:
                raise ValueError('Missing continuous-push settling interval')
            excluded = count + 1
        elif 'termination' in meta and 'input' in meta and 'final_base_velocity' in meta:
            # LiveSession.stop_recording stops motion before taking its final sample.
            excluded = 1
        else:
            continue
        if end - excluded <= record['frame_start']:
            raise ValueError('No supervised actions before forced stop')
        eligible[end-excluded:end] = False
    return eligible


def grouped_validation(arrays, records, rng):
    """Keep connected initial observations, saved starts and mirrored offsets together."""
    unique, starts = np.unique(arrays["episode_index"], return_index=True)
    groups = np.arange(len(unique))
    owners = {}
    for i, start in enumerate(starts):
        initial = tuple(arrays["states"][start])
        if "object_quat" in arrays:
            initial += tuple(arrays["object_quat"][start])
        keys = [("initial", initial)]
        if records is not None:
            meta = records[i]["original_metadata"].get("metadata", {})
            for field in ("recording_start_id", "source_operation_id", "physical_initial_family_id",
                          "physical_group_id", "original_episode_id", "parent_export_id"):
                value = meta.get(field)
                if value is not None and value != "":
                    if type(value) not in (str, int):
                        raise ValueError(f'Invalid grouping field: {field}')
                    keys.append((field, value))
            if "offset_mm" in meta:
                keys.append(("offset", abs(meta["offset_mm"])))
        for key in keys:
            other = owners.setdefault(key, i)
            if groups[i] != groups[other]:
                groups[groups == groups[i]] = groups[other]
    families = rng.permutation(np.unique(groups))
    count = max(1, len(families) // 5) if len(families) > 1 else 0
    return unique, unique[np.isin(groups, families[:count])], groups


def reviewed_records(path, info, archive, tool):
    """Bind the actual training snapshot to the ordered, original records."""
    path = Path(path)
    meta = info.get('metadata', {})
    batch_path = path.with_name('batch.json')
    demo = 'records' not in meta and 'batch' not in meta and not batch_path.exists() and path.name != 'selected.npz'
    if demo:
        if len(np.unique(archive['episode_index'])) == 1:
            return None
        # collect_scripted keeps the three originals beside demonstrations.npz.
        if not (info.get('source') == 'scripted' and info.get('speeds_m_s') and info.get('npz')):
            raise ValueError('Multi-episode training requires reviewed source records')
        root = Path(info['npz']).resolve().parent
        records = [dict(id=str(i), label=f'demo-{i}', source='scripted',
                        trajectory=str(root / f'episode-{i}' / 'trajectory.npz'))
                   for i in range(len(info['speeds_m_s']))]
    else:
        batch = read_json(batch_path)
        records = batch.get('records')
        if batch.get('status') != 'completed' or not records or meta.get('records', records) != records:
            raise ValueError('Incomplete or inconsistent reviewed batch')
        if any(not r.get('sha256') for r in records):
            raise ValueError('Missing original trajectory digest')
    expected, rebuilt = load_selection({'records': records})
    if demo:
        records = rebuilt['records']
    if tool != rebuilt['tool']:
        raise ValueError('Reviewed tool mismatch')
    for old, new in zip(records, rebuilt['records'], strict=True):
        for key in ('episode_index', 'frame_start', 'frame_stop', 'frames', 'original_metadata'):
            if old.get(key) != new[key]:
                raise ValueError(f'Reviewed record mismatch: {key}')
    for key, values in expected.items():
        if key not in archive:
            raise ValueError(f'Missing reviewed array: {key}')
        actual = archive[key]
        if key in ('states', 'actions') and path.name.endswith('-roundtrip.npz'):
            values = values.astype(np.float32)
        if not np.array_equal(actual, values):
            raise ValueError(f'Aggregate disagrees with original trajectories: {key}')
    return records


def iter_episode_rows(dataset, episode_index, episodes=None):
    """Index the full local dataset by absolute frame, even for sparse selections."""
    ids = np.asarray(episode_index)
    if ids.ndim != 1 or len(dataset) != len(ids) or not len(ids):
        raise ValueError('Expected the complete nonempty LeRobot dataset')
    starts = np.flatnonzero(np.r_[True, ids[1:] != ids[:-1]])
    if not np.array_equal(ids[starts], np.arange(len(starts))):
        raise ValueError('Expected consecutively numbered complete episodes')
    stops = np.r_[starts[1:], len(ids)]
    selected = list(range(len(starts))) if episodes is None else list(episodes)
    if not selected or len(set(selected)) != len(selected):
        raise ValueError('Empty or duplicate episode selection')
    for ep in selected:
        if type(ep) is not int or not 0 <= ep < len(starts):
            raise ValueError('Invalid episode selection')
        for index in range(starts[ep], stops[ep]):
            row = dataset[index]
            if any(np.asarray(row[k]).item() != v for k, v in
                   [('index', index), ('episode_index', ep), ('frame_index', index - starts[ep])]):
                raise ValueError(f'LeRobot frame identity mismatch at {index}')
            yield index, row


def verify_extra_features(root, arrays):
    """The reused exporter checks state/action; check remaining actual dataset features."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    dataset = LeRobotDataset(repo_id='local/srtp-lekiwi', root=root, download_videos=False)
    if len(dataset) != len(arrays['states']):
        raise ValueError('LeRobot readback frame count differs from selected NPZ')
    for index, row in iter_episode_rows(dataset, arrays['episode_index']):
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
