"""Import only this project's state-only recordings, local exports and BC weights."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import zipfile

import numpy as np

from .data import tool_marker, trajectory_tool
from .review_batch import ARRAY_KEYS, validate_arrays
from .replay3d import MODEL_DIR, POSE_FILE, copy_scene, load_pose_replay
from .simulation import ACTION_NAMES, STATE_NAMES
from .tools import resolve_tool


KINDS = ('trajectory', 'dataset', 'model', 'record')
MAX_FRAMES = 2_000_000
DATA_PATH = 'data/chunk-{chunk_index:03d}/file-{file_index:03d}.parquet'
DATA_COLUMNS = dict(zip(ARRAY_KEYS, ('observation.state', 'action', 'observation.sim_time',
                                    'episode_index', 'observation.object_quat')))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def object_json(path):
    if not path.is_file() or path.stat().st_size > 32 * 1024**2:
        raise ValueError(f'缺少有效 JSON：{path.name}')
    value = json.loads(path.read_text(encoding='utf-8-sig'))
    if not isinstance(value, dict):
        raise ValueError(f'JSON 不是对象：{path.name}')
    return value


def owned(root, relative):
    """Resolve only a manifest's files inside its own selected directory."""
    if not isinstance(relative, str) or not relative or '\\' in relative or ':' in relative:
        raise ValueError('清单里的文件必须使用相对路径。')
    path = PurePosixPath(relative)
    if path.is_absolute() or '..' in path.parts or not path.parts:
        raise ValueError('清单里的文件不在同一实验目录中。')
    result = root
    for part in path.parts:
        result = result / part
        if result.is_symlink():
            raise ValueError('不导入指向其他位置的文件链接。')
    if not result.exists():
        raise ValueError(f'清单引用的文件未随记录保存：{path.name}')
    return result


def episode_metadata(info):
    metadata = info.get('metadata', {})
    if not isinstance(metadata, dict):
        raise ValueError('轨迹来源信息无效。')
    records = metadata.get('records')
    if records is None:
        return {metadata.get('scene')}, None
    if not isinstance(records, list) or not records:
        raise ValueError('选集没有有效的回合来源。')
    indexes, scenes = set(), set()
    for member in records:
        if (not isinstance(member, dict) or type(member.get('episode_index')) is not int
                or member['episode_index'] in indexes or not isinstance(member.get('source'), str)
                or not isinstance(member.get('original_metadata'), dict)
                or not isinstance(member['original_metadata'].get('metadata', {}), dict)):
            raise ValueError('选集原始回合信息无效。')
        indexes.add(member['episode_index'])
        scenes.add(member['original_metadata'].get('metadata', {}).get('scene'))
    if metadata.get('scene') is not None:
        scenes.add(metadata['scene'])
    return scenes, indexes


def validate_recording(arrays, info):
    """Validate one or several already ordered episodes without changing data."""
    size = np.asarray(arrays['episode_index']).shape
    if len(size) != 1 or not 2 <= size[0] <= MAX_FRAMES:
        raise ValueError(f'不支持的轨迹帧数（有效范围 2 至 {MAX_FRAMES}）。')
    n = size[0]
    ep = arrays['episode_index']
    if ep.dtype.kind not in 'iu' or np.any(ep < 0):
        raise ValueError('回合编号必须是非负整数。')
    if any(value.ndim < 1 or len(value) != n for value in arrays.values()):
        raise ValueError('轨迹字段的帧数不一致。')
    starts = np.r_[0, 1 + np.flatnonzero(ep[1:] != ep[:-1]), n]
    observed = set(map(int, ep[starts[:-1]]))
    if len(observed) != len(starts) - 1:
        raise ValueError('同一回合的帧必须连续。')
    for lo, hi in zip(starts[:-1], starts[1:], strict=True):
        validate_arrays({k: v[lo:hi] for k, v in arrays.items()}, f'回合 {ep[lo]}')
    for key, expected in (('state_names', list(STATE_NAMES)), ('action_names', list(ACTION_NAMES))):
        if key in info and info[key] != expected:
            raise ValueError(f'轨迹列名与当前 SRTP 格式不匹配：{key}')
    if info.get('frames', n) != n or info.get('episodes', len(observed)) != len(observed):
        raise ValueError('轨迹帧数或回合数与来源文件不匹配。')
    scenes, declared = episode_metadata(info)
    if declared is not None and declared != observed:
        raise ValueError('选集回合来源与数据的回合编号不匹配。')
    if not scenes <= {'push', 'grasp', 'default', None}:
        raise ValueError('未知的仿真场景。')
    scene_types = scenes & {'push', 'grasp'}
    if (not scene_types and info.get('source') == 'scripted'
            and 'speeds_m_s' in info and 'minimum_push_m' in info):
        scene_types = {'push'}
    if len(scene_types) > 1:
        raise ValueError('推物和夹持必须分别导入，请先拆分选集。')
    return n, len(observed), next(iter(scene_types), None)


def read_npz(source, output):
    if source.suffix.lower() != '.npz' or not source.is_file():
        raise ValueError('请选择 SRTP 轨迹或筛选合并后的 .npz 文件。')
    shutil.copyfile(source, output)
    # Limit memory use before NumPy reads compressed arrays; never extract paths.
    with zipfile.ZipFile(output) as z:
        entries = z.infolist()
        if len(entries) > 12 or sum(entry.file_size for entry in entries) > 512 * 1024**2:
            raise ValueError('轨迹超出本地实验台可导入的大小。')
    source_json = source.with_suffix('.json')
    if source_json.is_symlink() or not source_json.is_file():
        raise ValueError('轨迹需要同名 JSON 来源文件，不能用链接代替。')
    info = object_json(source_json)
    with np.load(output, allow_pickle=False) as archive:
        if not set(ARRAY_KEYS) <= set(archive.files):
            raise ValueError('此 NPZ 不是 SRTP 五组时序数组。')
        tool = trajectory_tool(info, archive)
        arrays = {k: archive[k] for k in ARRAY_KEYS}
    return arrays, info, tool


def read_lerobot(root):
    """Read canonical SRTP Parquet shards directly; no Hub or executable dataset loaders."""
    from pyarrow.parquet import ParquetFile

    if not root.is_dir():
        raise ValueError('请选择包含 meta 和 data 的 LeRobot v3 文件夹。')
    info = object_json(owned(root, 'meta/info.json'))
    if (info.get('codebase_version') != 'v3.0' or info.get('robot_type') != 'lekiwi_sim'
            or info.get('data_path') != DATA_PATH or info.get('video_path') is not None
            or info.get('fps') != 30):
        raise ValueError('仅支持 SRTP 导出的无视频 LeRobot v3 文件夹。')
    features = info.get('features', {})
    for key, names in (('observation.state', STATE_NAMES), ('action', ACTION_NAMES),
                       ('observation.object_quat', ('w', 'x', 'y', 'z')),
                       ('observation.sim_time', ('seconds',))):
        if features.get(key) != {'dtype': 'float32', 'shape': [len(names)], 'names': list(names)}:
            raise ValueError(f'LeRobot 数据列与 SRTP 不匹配：{key}')
    n = info.get('total_frames')
    if type(n) is not int or not 2 <= n <= MAX_FRAMES:
        raise ValueError('LeRobot 帧数无效，或超出本地导入范围。')
    task_path = owned(root, 'meta/tasks.parquet')
    tasks = ParquetFile(task_path).read(columns=['task_index', '__index_level_0__'])
    task_by_index = dict(zip(tasks['task_index'].to_pylist(), tasks['__index_level_0__'].to_pylist(), strict=True))
    if len(task_by_index) != len(tasks):
        raise ValueError('LeRobot 任务编号不唯一。')
    if not (root / 'meta/srtp_tool.json').is_file():
        raise ValueError('LeRobot 文件夹缺少 meta/srtp_tool.json；请补齐或导入回读 NPZ 和同名 JSON。')
    tool = resolve_tool(object_json(owned(root, 'meta/srtp_tool.json'))).to_dict()
    pieces = {k: [] for k in ARRAY_KEYS}
    task_by_episode, data_hashes = {}, {}
    rows = 0
    columns = [*DATA_COLUMNS.values(), 'index', 'task_index']
    data = owned(root, 'data')
    for candidate in sorted(data.glob('chunk-*/file-*.parquet')):
        rel = candidate.relative_to(root).as_posix()
        if not re.fullmatch(r'data/chunk-\d+/file-\d+\.parquet', rel):
            raise ValueError('LeRobot 存储分片名无效。')
        path = owned(root, rel)
        data_hashes[rel] = digest(path)
        for batch in ParquetFile(path).iter_batches(batch_size=8192, columns=columns, use_threads=False):
            table = batch.to_pydict()
            indexes = table['index']
            if indexes != list(range(rows, rows + len(indexes))) or rows + len(indexes) > n:
                raise ValueError('LeRobot 数据帧有缺失、重复或乱序。')
            rows += len(indexes)
            group = [np.asarray(table[value]) for value in DATA_COLUMNS.values()]
            group[2] = group[2].reshape(-1)
            for key, arr in zip(ARRAY_KEYS, group, strict=True):
                pieces[key].append(arr.astype(np.float32) if key in ('states', 'actions', 'object_quat') else arr)
            for episode, task in zip(table['episode_index'], table['task_index'], strict=True):
                if task not in task_by_index or task_by_episode.setdefault(episode, task) != task:
                    raise ValueError('LeRobot 回合的任务标注缺失或不一致。')
    if rows != n:
        raise ValueError('LeRobot 文件夹不完整或帧数不匹配。')
    records = []
    for episode, task in task_by_episode.items():
        text = task_by_index[task]
        match = re.fullmatch(r'([^:\n]{1,120}): (simple simulated pushing|simple simulated grasping|simulated manipulation \(scene unspecified\)); pipeline demonstration', text)
        if not match:
            raise ValueError('LeRobot 任务说明不符合 SRTP 导出格式。')
        origin, description = match.groups()
        scene = {'simple simulated pushing': 'push', 'simple simulated grasping': 'grasp'}.get(description)
        records.append({'episode_index': episode, 'source': origin, 'original_metadata': {
            'source': origin, 'metadata': {'scene': scene, 'tool': tool}}, 'lerobot_task': text})
    source_kinds = {r['source'] for r in records}
    source = next(iter(source_kinds)) if len(source_kinds) == 1 else 'mixed'
    result = {'source': source, 'frames': n, 'episodes': info.get('total_episodes'),
              'metadata': {'tool': tool, 'records': records}}
    return {k: np.concatenate(v) for k, v in pieces.items()}, result, tool, data_hashes


def choose_record(source):
    if source.name not in ('record.json', 'batch.json'):
        raise ValueError('请选择实验记录 record.json 或选集批次 batch.json。')
    info = object_json(source)
    root = source.parent
    if source.name == 'batch.json':
        if not isinstance(info.get('records'), list) or not info.get('sha256'):
            raise ValueError('不是 SRTP 批次报告。')
        return owned(root, 'selected.npz'), None, None, info
    files = info.get('files')
    if not isinstance(files, dict):
        raise ValueError('实验记录没有可导入的相对文件清单。')
    candidate = files.get('trajectory') or files.get('roundtrip')
    return (owned(root, candidate) if candidate else None,
            owned(root, files['dataset_dir']) if files.get('dataset_dir') and not candidate else None,
            owned(root, files['model']) if files.get('model') else None, info)


def import_assets(source, kind, output):
    source, output = Path(source), Path(output)
    if not output.is_dir() or any(output.iterdir()):
        raise ValueError('导入工作目录必须为空。')
    if not source.exists():
        raise ValueError('在 WSL 中无法读取所选文件或目录。')
    npz = source if kind == 'trajectory' else None
    lerobot = source if kind == 'dataset' else None
    model = source if kind == 'model' else None
    supplied_info = {}
    if kind == 'record':
        npz, lerobot, model, supplied_info = choose_record(source)
    if not (npz or lerobot or model):
        raise ValueError('未发现可以一起导入的轨迹、数据集或模型文件。')
    result = {'kind': kind, 'filename': source.name, 'tool': None, 'scene': None,
              'label': str(supplied_info.get('label') or source.stem)[:120]}
    if isinstance(supplied_info.get('params'), dict):
        result['params'] = supplied_info['params']
    if supplied_info.get('id'):
        result['source_record_id'] = str(supplied_info['id'])[:100]
    path = output / 'trajectory.npz'
    if npz or lerobot:
        if npz:
            arrays, info, tool = read_npz(npz, path)
            result['trajectory_sha256'] = digest(path)
            if source.name == 'batch.json' and supplied_info['sha256'] != result['trajectory_sha256']:
                raise ValueError('批次报告记录的轨迹校验值与选集文件不一致。')
        else:
            arrays, info, tool, hashes = read_lerobot(lerobot)
            result['lerobot_data_sha256'] = hashes
        frames, episodes, scene = validate_recording(arrays, info)
        original_scene = supplied_info.get('scene')
        if original_scene in ('push', 'grasp') and scene and scene != original_scene:
            raise ValueError('记录声明的场景与轨迹不一致。')
        scene = scene or (original_scene if original_scene in ('push', 'grasp') else None)
        if scene == 'grasp' and not resolve_tool(tool).supports_grasp:
            raise ValueError('夹持回合不能使用推板。')
        if not npz:
            with path.open('xb') as stream:
                np.savez_compressed(stream, srtp_tool_json=tool_marker(tool), **arrays)
            result['trajectory_sha256'] = digest(path)
        origin = info.get('source', 'unspecified')
        if not isinstance(origin, str) or not origin:
            raise ValueError('轨迹来源标注无效。')
        info.update(source=origin, frames=frames, episodes=episodes,
                    state_names=list(STATE_NAMES), action_names=list(ACTION_NAMES))
        info['metadata'] = dict(info.get('metadata', {}), tool=tool)
        if 'operator_verified' in info['metadata']:
            result['source_operator_verified'] = info['metadata']['operator_verified']
        info['metadata']['operator_verified'] = False
        if scene:
            info['metadata']['scene'] = scene
        if npz and info['metadata'].get('replay3d'):
            try:
                replay = load_pose_replay(npz)
                if replay is None or info['metadata']['replay3d']['trajectory_sha256'] != digest(path):
                    raise ValueError('未找到与此轨迹精确对应的三维附件。')
                src_scene = npz.parent / MODEL_DIR
                copy_scene(src_scene, output / MODEL_DIR, replay.manifest)
                shutil.copyfile(src_scene / 'manifest.json', output / MODEL_DIR / 'manifest.json')
                shutil.copyfile(npz.parent / POSE_FILE, output / POSE_FILE)
                result['replay3d'] = 'exact'
            except (OSError, ValueError, RuntimeError, TypeError, KeyError, zipfile.BadZipFile):
                # Missing optional assets must not destroy a valid 2D import.
                (output / POSE_FILE).unlink(missing_ok=True)
                shutil.rmtree(output / MODEL_DIR, ignore_errors=True)
                info['metadata'].pop('replay3d', None)
                info['metadata']['replay3d_unavailable'] = '原存档的精确三维附件缺失或不匹配；只保留二维轨迹。'
                result['replay3d'] = 'unavailable'
        path.with_suffix('.json').write_text(json.dumps(info, ensure_ascii=False, allow_nan=False) + '\n',
                                             encoding='utf-8')
        result.update(trajectory='trajectory.npz', frames=frames, episodes=episodes, scene=scene,
                      tool=tool, source=origin)
    if model:
        from .import_model import inspect_model
        if model.suffix.lower() != '.pt' or not model.is_file() or model.stat().st_size > 64 * 1024**2:
            raise ValueError('请选择 SRTP 训练生成的 .pt 行为克隆检查点。')
        target = output / 'model.pt'
        shutil.copyfile(model, target)
        info = inspect_model(target)
        if result['tool'] is not None and result['tool'] != info['tool']:
            raise ValueError('记录内的模型和轨迹使用了不同末端配置。')
        result.update(model='model.pt', model_info=info, tool=info['tool'])
        if not result['scene'] and supplied_info.get('scene') in ('push', 'grasp'):
            result['scene'] = supplied_info['scene']
    if supplied_info.get('tool') is not None and resolve_tool(supplied_info['tool']).to_dict() != result['tool']:
        raise ValueError('原实验记录的末端配置与导入材料不一致。')
    if kind == 'record':
        archived = output / 'source-record.json'
        shutil.copyfile(source, archived)
        if object_json(archived) != supplied_info:
            raise ValueError('实验记录在导入过程中变化，请重试。')
        result.update(source_manifest=archived.name, source_manifest_sha256=digest(archived))
    (output / 'import.json').write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + '\n',
                                       encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kind', choices=KINDS, required=True)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        import_assets(args.source, args.kind, args.output)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, zipfile.BadZipFile) as exc:
        print(f'无法导入：{exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
