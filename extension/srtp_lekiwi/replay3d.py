"""Portable exact native replay of sampled generalized simulator state."""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import numpy as np

from .data import trajectory_tool


POSE_FILE = 'trajectory-poses.npz'
MODEL_DIR = 'replay-model'
VERSION = 'srtp-pose-replay-v1'
LAYOUT = ('nq', 'nv', 'na')
MAX_MODEL_BYTES = 64 * 1024**2


def digest(path):
    with path.open('rb') as source:
        return hashlib.file_digest(source, 'sha256').hexdigest()


def snapshot_pose(data):
    """Same integration state as the live native binary stream, no step."""
    return np.concatenate((data.qpos, data.qvel, data.act))


@dataclass(frozen=True)
class PoseReplay:
    model: object
    model_path: Path
    manifest: dict
    timestamps: np.ndarray
    episode_index: np.ndarray
    qpos: np.ndarray
    qvel: np.ndarray
    act: np.ndarray

    def frame(self, i):
        return np.concatenate((self.qpos[i], self.qvel[i], self.act[i]))


def _portable_manifest(source):
    """Use the existing native scene declaration, not a reconstructed scene."""
    portable = {key: source[key] for key in (*LAYOUT, 'version', 'mode', 'tool', 'files', 'joints')}
    if (portable['mode'] not in ('push', 'grasp') or not isinstance(portable['files'], dict)
            or not 0 < len(portable['files']) <= 96 or 'scene.xml' not in portable['files']
            or any(type(portable[key]) is not int or not 0 <= portable[key] <= 256 for key in LAYOUT)
            or portable['nq'] < 1):
        raise ValueError('无效的三维场景清单。')
    for key, value in portable['files'].items():
        if (key != 'scene.xml' and not re.fullmatch(r'assets/[0-9a-f]{16}\.(stl|obj|msh|ply|png|jpg|jpeg)', key)
                or not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value)):
            raise ValueError('三维场景的资源路径或校验值无效。')
    return portable


def _bundle_file(root, key):
    path = root / key
    if root.is_symlink() or path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(f'三维回看缺少独立存档的文件：{path.name}')
    return path


def copy_scene(source, destination, manifest, *, link=False):
    """Portable XML and its asset float data; never link to imported user files."""
    source, destination = Path(source), Path(destination)
    manifest = _portable_manifest(manifest)
    destination.mkdir(exist_ok=False)
    for name, expected in manifest['files'].items():
        origin = _bundle_file(source, name)
        target = destination / name
        target.parent.mkdir(exist_ok=True)
        if not link:
            shutil.copyfile(origin, target)
        else:
            try:
                os.link(origin, target)
            except OSError:
                shutil.copyfile(origin, target)
        if digest(target) != expected:
            raise ValueError(f'三维场景资源已经变化：{target.name}')
    (destination / 'manifest.json').write_text(json.dumps(manifest, sort_keys=True) + '\n',
                                               encoding='utf-8')
    return manifest


def write_pose_replay(trajectory, poses, scene, manifest):
    """Add an exact optional sibling archive to a newly generated trajectory."""
    trajectory = Path(trajectory)
    info_path = trajectory.with_suffix('.json')
    info = json.loads(info_path.read_text(encoding='utf-8'))
    if 'replay3d' in info.get('metadata', {}):
        raise ValueError('该轨迹已有三维回看。')
    archived_model = trajectory.parent / MODEL_DIR
    pose_path = trajectory.parent / POSE_FILE
    if archived_model.exists() or pose_path.exists():
        raise FileExistsError('三维回看产物已存在。')
    manifest = _portable_manifest(manifest)
    with np.load(trajectory, allow_pickle=False) as npz:
        timestamps = npz['timestamps']
        episodes = npz['episode_index']
        if trajectory_tool(info, npz) != manifest['tool']:
            raise ValueError('三维场景的末端规格与轨迹不一致。')
    packed = np.asarray(poses, dtype=np.float64)
    if (packed.shape != (len(timestamps), sum(manifest[k] for k in LAYOUT))
            or not np.isfinite(packed).all() or len(np.unique(episodes)) != 1):
        raise ValueError('三维姿态需要与单回合所有帧一一对应。')
    nq, nv, na = (manifest[k] for k in LAYOUT)
    copy_scene(scene, archived_model, manifest, link=True)
    with pose_path.open('xb') as stream:
        np.savez_compressed(stream, timestamps=timestamps, episode_index=episodes,
                            qpos=packed[:, :nq], qvel=packed[:, nq:nq+nv], act=packed[:, nq+nv:nq+nv+na])
    info.setdefault('metadata', {})['replay3d'] = {
        'format': VERSION, 'trajectory_sha256': digest(trajectory), 'pose_sha256': digest(pose_path),
        'model_manifest_sha256': digest(archived_model / 'manifest.json'),
    }
    temporary = info_path.with_suffix('.json.tmp')
    with temporary.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(info, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    temporary.replace(info_path)
    return info['metadata']['replay3d']


def _load_model(folder, manifest):
    """Compile only this bundle's vetted resources in a virtual file system."""
    import mujoco

    if manifest['version'] != mujoco.__version__:
        raise ValueError('录制和当前视口使用的 MuJoCo 版本不同。')
    content = {}
    size = 0
    for name, checksum in manifest['files'].items():
        path = _bundle_file(folder, name)
        size += path.stat().st_size
        if size > MAX_MODEL_BYTES:
            raise ValueError('三维场景资源过大。')
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError(f'三维场景资源校验不一致：{path.name}')
        content[name] = data
    raw = content.pop('scene.xml')
    if len(raw) > 2 * 1024**2 or b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():
        raise ValueError('三维场景 XML 无效。')
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ValueError('三维场景 XML 损坏。') from exc
    if root.tag != 'mujoco':
        raise ValueError('三维场景 XML 不属于 MuJoCo。')
    for element in root.iter():
        if (element.tag in ('include', 'extension', 'plugin', 'attach')
                or 'plugin' in element.attrib or any(k in element.attrib for k in ('assetdir', 'meshdir', 'texturedir'))
                or ('file' in element.attrib and element.attrib['file'] not in content)):
            raise ValueError('三维场景引用了存档以外的资源或插件。')
    try:
        model = mujoco.MjModel.from_xml_string(raw.decode('utf-8'), content)
    except (ValueError, RuntimeError) as exc:
        raise ValueError('不能恢复三维场景模型。') from exc
    joint_names = [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, i) for i in range(model.njnt)]
    if tuple(getattr(model, key) for key in LAYOUT) != tuple(manifest[key] for key in LAYOUT) \
            or joint_names != manifest['joints']:
        raise ValueError('三维场景的关节和姿态维数不匹配。')
    return model


def load_pose_replay(trajectory):
    """Return exact per-frame simulation poses. Old state-only data returns None."""
    trajectory = Path(trajectory)
    sidecar = trajectory.with_suffix('.json')
    if not sidecar.is_file():
        return None
    if sidecar.is_symlink():
        raise ValueError('三维回看不接受元数据链接。')
    info = json.loads(sidecar.read_text(encoding='utf-8'))
    descriptor = (info.get('metadata') or {}).get('replay3d')
    if descriptor is None:
        return None
    if not isinstance(descriptor, dict) or descriptor.get('format') != VERSION:
        raise ValueError('未知的三维回看存档格式。')
    folder = trajectory.parent / MODEL_DIR
    manifest_path = _bundle_file(folder, 'manifest.json')
    pose_path = _bundle_file(trajectory.parent, POSE_FILE)
    if manifest_path.stat().st_size > 64 * 1024 or pose_path.stat().st_size > 96 * 1024**2:
        raise ValueError('三维回看存档过大。')
    for path, field in ((trajectory, 'trajectory_sha256'), (manifest_path, 'model_manifest_sha256'),
                        (pose_path, 'pose_sha256')):
        if digest(path) != descriptor.get(field):
            raise ValueError(f'三维回看校验未通过：{path.name}')
    manifest = _portable_manifest(json.loads(manifest_path.read_text(encoding='utf-8')))
    named_scene = (info.get('metadata') or {}).get('scene')
    if named_scene in ('push', 'grasp') and named_scene != manifest['mode']:
        raise ValueError('三维场景与轨迹场景不一致。')
    with np.load(trajectory, allow_pickle=False) as npz:
        timestamps, episodes = (npz[k] for k in ('timestamps', 'episode_index'))
        if trajectory_tool(info, npz) != manifest['tool']:
            raise ValueError('三维回看末端规格与轨迹不一致。')
    if (timestamps.ndim != 1 or not len(timestamps) or episodes.shape != timestamps.shape
            or not np.isfinite(timestamps).all() or np.any(np.diff(timestamps) <= 0)
            or len(np.unique(episodes)) != 1):
        raise ValueError('三维回看必须与一个时间有序的回合对应。')
    with ZipFile(pose_path) as archive:
        expected_bytes = len(timestamps) * (sum(manifest[key] for key in LAYOUT) + 2) * 8
        members = archive.infolist()
        if len(members) != 5 or sum(member.file_size for member in members) > expected_bytes + 8192:
            raise ValueError('三维姿态存档的尺寸与轨迹不一致。')
    with np.load(pose_path, allow_pickle=False) as pose:
        if (not np.array_equal(pose['timestamps'], timestamps)
                or not np.array_equal(pose['episode_index'], episodes)):
            raise ValueError('三维回看与轨迹没有逐帧对齐。')
        qpos, qvel, act = (pose[name] for name in ('qpos', 'qvel', 'act'))
    for name, arr in zip(LAYOUT, (qpos, qvel, act), strict=True):
        if arr.dtype != np.float64 or arr.shape != (len(timestamps), manifest[name]) or not np.isfinite(arr).all():
            raise ValueError('三维回看包含无效姿态。')
        arr.setflags(write=False)
    model = _load_model(folder, manifest)
    timestamps.setflags(write=False)
    episodes.setflags(write=False)
    return PoseReplay(model, folder / 'scene.xml', manifest, timestamps, episodes, qpos, qvel, act)
