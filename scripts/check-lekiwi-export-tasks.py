"""Check export paths and task labels on synthetic NPZs. Use --real for an installed local LeRobot."""
import argparse
from contextlib import nullcontext
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / 'extension'))


class Array(np.ndarray):
    def numpy(self):
        return np.asarray(self)


class WriterSpy:
    """Capture actual add_frame arguments; emulate only local numeric readback."""
    rows = {}

    @classmethod
    def create(cls, *, root, **kwargs):
        cls.rows[root] = []
        return cls(root=root)

    def __init__(self, *, root, **kwargs):
        self.frames = self.rows[root]
        self.episode = 0
        self.start = 0

    def add_frame(self, row):
        self.frames.append({**{k: v.view(Array) if isinstance(v, np.ndarray) else v
                               for k, v in row.items()}, 'episode_index': self.episode,
                            'index': len(self.frames), 'frame_index': len(self.frames) - self.start})

    def save_episode(self):
        self.episode += 1
        self.start = len(self.frames)

    def finalize(self):
        pass

    def __len__(self):
        return len(self.frames)

    def __getitem__(self, i):
        return self.frames[i]


def check(root):
    from lerobot.datasets.lerobot_dataset import LeRobotDataset
    from srtp_lekiwi.data import _episode_tasks, export_lerobot, save_trajectory
    from srtp_lekiwi.review_batch import export_batch

    def capture(name, frames, metadata, source='keyboard', initial=0):
        path = root / (name + '.npz')
        rows = [(dict(timestamp=i / 30, state=np.full(15, initial + i), object_quat=[1, 0, 0, 0]),
                 np.zeros(9)) for i in range(frames)]
        save_trajectory(path, rows, source=source, metadata=metadata)
        return dict(id=name, label=name, trajectory=str(path), source=source)

    def tasks(path):
        ds = LeRobotDataset(repo_id='local/srtp-lekiwi', root=path, download_videos=False)
        return [ds[i]['task'] for i in range(len(ds))]

    push = capture('push', 2, {'scene': 'push', 'cube_side_m': .08})
    grasp = capture('grasp', 3, {'scene': 'grasp', 'cube_side_m': .03}, 'gamepad')
    old = capture('old', 2, {}, initial=1)
    scripted = capture('scripted', 2, {}, 'scripted')
    sidecar = Path(scripted['trajectory']).with_suffix('.json')
    info = json.loads(sidecar.read_text(encoding='utf-8'))
    info.update(speeds_m_s=[.04], minimum_push_m=.02)
    sidecar.write_text(json.dumps(info), encoding='utf-8')

    # A rejected export must not even start the writer or alter any source bytes.
    with TemporaryDirectory() as folder:
        case = Path(folder)
        trial = case / 'trial.npz'
        trial.write_bytes((root / 'grasp.npz').read_bytes())
        (case / 'trial.json').write_bytes((root / 'grasp.json').read_bytes())
        (case / 'bare.npz').write_bytes(trial.read_bytes())
        (case / 'occupied').mkdir()
        (case / 'existing.json').write_bytes(b'old report')
        (case / 'saved-roundtrip.npz').write_bytes(b'old readback')

        def snapshot():
            return {p.name: p.read_bytes() if p.is_file() else None for p in case.iterdir()}

        before = snapshot()
        with patch.object(LeRobotDataset, 'create', side_effect=AssertionError('writer started')):
            for name in ('trial', 'trial.v2', 'occupied', 'existing', 'saved'):
                with TestCase().assertRaises(FileExistsError):
                    export_lerobot(trial, case / name)
            with TestCase().assertRaises(ValueError):
                export_lerobot(case / 'bare.npz', case / 'bare')
            with TestCase().assertRaises(ValueError):
                export_lerobot(trial, case / 'dataset.json')
        assert snapshot() == before
        print('PASS: 7 export conflicts rejected before create; files unchanged byte-for-byte')

    actual = {}
    for item in (grasp, old, scripted):
        out = root / ('export-' + item['id'])
        result = export_lerobot(item['trajectory'], out)
        assert json.loads(out.with_suffix('.json').read_text(encoding='utf-8')) == result
        assert Path(result['roundtrip_npz']).is_file()
        actual[item['id']] = tasks(out)

    # Exercise the batch API directly; the web UI normally splits scenes into sessions.
    batch = root / 'batch'
    batch.mkdir()
    selection = batch / 'selection.json'
    selection.write_text(json.dumps({'records': [push, grasp, old]}), encoding='utf-8')
    report = export_batch(selection, batch)
    assert 'task' in report['readback_features']
    actual['batch'] = tasks(batch / 'lerobot')
    print(json.dumps(actual))
    pushing = 'keyboard: simple simulated pushing; pipeline demonstration'
    grasping = 'gamepad: simple simulated grasping; pipeline demonstration'
    neutral = 'keyboard: simulated manipulation (scene unspecified); pipeline demonstration'
    assert actual['grasp'] == [grasping] * 3
    assert actual['old'] == [neutral] * 2
    assert actual['scripted'] == ['scripted: simple simulated pushing; pipeline demonstration'] * 2
    assert actual['batch'] == [pushing] * 2 + [grasping] * 3 + [neutral] * 2

    if LeRobotDataset is WriterSpy:
        # Pair by explicit episode index, never JSON list order. Refuse ambiguous IDs.
        info = json.loads((batch / 'selected.json').read_text(encoding='utf-8'))
        records = info['metadata']['records']
        records.reverse()
        assert _episode_tasks(info, 'mixed', range(3)) == {0: pushing, 1: grasping, 2: neutral}
        records[0]['episode_index'] = 0
        with TestCase().assertRaisesRegex(ValueError, 'episode indices'):
            _episode_tasks(info, 'mixed', range(3))

        # A reader returning intact numeric arrays but a different task must fail.
        read = WriterSpy.__getitem__

        def corrupted(self, index):
            row = read(self, index)
            return dict(row, task='wrong') if index == 1 else row

        with patch.object(WriterSpy, '__getitem__', corrupted):
            with TestCase().assertRaisesRegex(ValueError, 'task readback mismatch at frame 1'):
                export_lerobot(grasp['trajectory'], root / 'corrupted')
        assert not (root / 'corrupted.json').exists()
        print('PASS: reordered metadata, duplicate episode rejection, wrong task rejection')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--real', action='store_true', help='require existing LeRobot and simulator dependencies')
    parser.add_argument('--output', type=Path, help='retain evidence in a new directory')
    options = parser.parse_args()
    real = options.real
    stubs = {} if real else {
        'lerobot.datasets.lerobot_dataset': SimpleNamespace(LeRobotDataset=WriterSpy),
        'lekiwi_sim.kinematics': SimpleNamespace(LeKiwiMobileBase=None),
        'lekiwi_sim.standalone_mujoco_sim': SimpleNamespace(get_scene_path=None),
        'mujoco': SimpleNamespace(),
    }
    with nullcontext() if real else patch.dict(sys.modules, stubs):
        if options.output:
            options.output.mkdir()
            check(options.output.resolve())
        else:
            with TemporaryDirectory() as folder:
                check(Path(folder))
    print('PASS:', 'local LeRobot' if real else 'writer spy (not a LeRobot disk roundtrip)')
