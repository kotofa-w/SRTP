"""Regression tests for the raw pose archive and optional exact replay."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import mujoco
import numpy as np

from srtp_lekiwi.desktop_source import HEADER, prepare, snapshot
from srtp_lekiwi.replay3d import load_pose_replay
from srtp_lekiwi.rollout import rollout


class PoseArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_captured_pose_matches_stream_after_transfer_is_removed(self):
        live = self.root / 'live'
        live.mkdir()
        transfer = self.root / 'native-transfer'
        session, manifest = prepare(transfer, 'push', session_output=live, tool='plate')
        native_model = mujoco.MjModel.from_xml_path(str(transfer / 'scene.xml'))
        shutil.rmtree(transfer)  # Native presentation has already loaded it.
        capture = self.root / 'take'
        capture.mkdir()
        session.start_recording(str(capture))
        origin = session.sim.data.time
        frames = [snapshot(session, 1, 0, 0, origin)]
        action = session.sim.action.copy()
        action[6] = .045
        for i in range(3):
            samples = []
            session.tick(command=action, on_snapshot=lambda s: samples.append(snapshot(s, 1, 0, i + 1, origin)))
            frames.append(samples[-1])
        session.stop_recording()
        trajectory = capture / 'trajectory.npz'
        with patch.object(mujoco, 'mj_step', side_effect=AssertionError('Do not step physics in a loader')):
            replay = load_pose_replay(trajectory)
        self.assertEqual(len(replay.timestamps), 4)
        self.assertEqual(replay.manifest['tool'], manifest['tool'])
        original, duplicate = mujoco.MjData(native_model), mujoco.MjData(replay.model)
        for i, binary in enumerate(frames):
            pose = np.frombuffer(binary, offset=HEADER.size, dtype='<f8')
            np.testing.assert_array_equal(replay.frame(i), pose)
            self.assertEqual(replay.timestamps[i], HEADER.unpack_from(binary)[-1])
            for model, data in ((native_model, original), (replay.model, duplicate)):
                data.qpos[:] = replay.qpos[i]
                data.qvel[:] = replay.qvel[i]
                data.act[:] = replay.act[i]
                mujoco.mj_forward(model, data)
            np.testing.assert_array_equal(original.geom_xpos, duplicate.geom_xpos)
            np.testing.assert_array_equal(original.geom_xmat, duplicate.geom_xmat)
        self.assertFalse(replay.qpos.flags.writeable)
        (capture / 'trajectory-poses.npz').unlink()
        with self.assertRaisesRegex(ValueError, '缺少'):
            load_pose_replay(trajectory)
        # A missing optional archive does not remove any unreconstructed state.
        with np.load(trajectory, allow_pickle=False) as data:
            self.assertEqual(data['states'].shape, (4, 15))

    def test_rollout_opt_in_does_not_change_training_arrays(self):
        def zero(state, _):
            return np.r_[state[:6], 0., 0., 0.]
        for enabled in (False, True):
            rollout(zero, self.root / str(enabled), source='test-3d',
                    duration=.15, tool='claw', record_3d=enabled)
        plain = self.root / 'False' / 'trajectory.npz'
        rich = self.root / 'True' / 'trajectory.npz'
        self.assertIsNone(load_pose_replay(plain))
        replay = load_pose_replay(rich)
        self.assertEqual(replay.manifest['mode'], 'push')
        with np.load(plain, allow_pickle=False) as a, np.load(rich, allow_pickle=False) as b:
            for field in ('states', 'actions', 'object_quat', 'timestamps', 'episode_index'):
                np.testing.assert_array_equal(a[field], b[field])
        info = json.loads(rich.with_suffix('.json').read_text(encoding='utf-8'))
        self.assertEqual(info['metadata']['replay3d']['format'], 'srtp-pose-replay-v1')


if __name__ == '__main__':
    unittest.main()
