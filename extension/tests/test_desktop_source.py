"""Native transport regression checks; run in the existing LeKiwi Python env."""
import hashlib
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

from srtp_lekiwi.desktop_source import HEADER, automatic_action, offline, prepare
from srtp_lekiwi.live_session import LiveSession, PERIOD


class DesktopSourceTests(unittest.TestCase):
    def test_saved_start_persists_and_replays_the_same_first_frame(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ('first', 'second', 'other', 'take1', 'take2'):
                (root / name).mkdir()
            session = LiveSession(root / 'first', mode='push', preview=False)
            try:
                action = session.sim.action.copy()
                action[1] += 8
                action[6] = .04
                for _ in range(15):
                    session.tick(command=action)
                session.stop_motion('release')
                pos = session.sim.data.qpos.copy()
                def send(action, **params):
                    return session.command(dict(action=action, **params), time.monotonic())

                key = send('save_start', name='  左侧推物  ')['start_id']
                old = session.save_start()
                self.assertNotEqual(old, key)
                self.assertEqual(send('list_starts')['names'], {key: '左侧推物'})
                path = root / 'recording-starts' / 'push' / (key + '.json')
                original = path.read_bytes()
                send('rename_start', start_id=old, name='旧起点')
                send('rename_start', start_id=old, name='')
                send('rename_start', start_id=key, name='正前方')
                for bad in ('x' * 33, 'a\nb', None):
                    with self.assertRaises(ValueError):
                        send('rename_start', start_id=key, name=bad)
                self.assertEqual(original, path.read_bytes())
            finally:
                session.close('test')
            other = LiveSession(root / 'other', mode='grasp', preview=False)
            try:
                self.assertNotIn(key, other.list_starts())
                with self.assertRaises(ValueError):
                    other.reset(key)
            finally:
                other.close('test')
            session = LiveSession(root / 'second', mode='push', preview=False)
            try:
                self.assertIn(key, session.list_starts())
                self.assertEqual(send('list_starts')['names'], {key: '正前方', old: ''})
                for name in ('take1', 'take2'):
                    session.tick(command=action)
                    session.command(dict(action='start_recording', start_id=key,
                                         output=str(root / name)), time.monotonic())
                    np.testing.assert_array_equal(session.sim.data.qpos, pos)
                    np.testing.assert_array_equal(session.sim.data.qvel, 0.)
                    self.assertEqual(session.step_index, 0)
                    with self.assertRaises(ValueError):
                        session.save_start()
                    with self.assertRaises(ValueError):
                        send('rename_start', start_id=key, name='禁止改名')
                    with self.assertRaises(ValueError):
                        session.reset(key)
                    for _ in range(5):
                        session.tick()
                    session.stop_recording()
                    meta = json.loads((root / name / 'trajectory.json').read_text())
                    self.assertEqual(meta['metadata']['recording_start_id'], key)
                with np.load(root / 'take1/trajectory.npz') as a, np.load(root / 'take2/trajectory.npz') as b:
                    for field in ('states', 'object_quat', 'actions', 'timestamps'):
                        np.testing.assert_array_equal(a[field], b[field])
                session.reset()
                self.assertFalse(np.array_equal(session.sim.data.qpos, pos))
                baseline = session.sim.data.qpos.copy()
                (root / 'recording-starts' / 'push' / (key + '.json')).write_text('{}')
                with self.assertRaises(ValueError):
                    session.reset(key)
                np.testing.assert_array_equal(session.sim.data.qpos, baseline)
            finally:
                session.close('test')

    def test_manual_desk_recording_and_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            work, capture = root / 'live', root / 'record'
            work.mkdir()
            capture.mkdir()
            session, _ = prepare(root / 'portable', 'push', session_output=work)
            try:
                def command(action, **kw):
                    session.command(dict(action=action, owner='manual', **kw), time.monotonic())
                command('start_recording', take_control=True, reset=True, output=str(capture))
                self.assertEqual(session.controller, 'manual')
                command('input', seq=1, keys=['w'], remaining_ms=150)
                session.tick()
                command('pause_recording')
                self.assertIsNone(session.controller)
                command('resume_recording')
                with self.assertRaises(ValueError):
                    command('acquire')
                session.tick()
                command('stop_recording')
                metadata = json.loads((capture / 'trajectory.json').read_text())['metadata']
                self.assertEqual(metadata['input'], 'desktop-keyboard')
                self.assertEqual(metadata['key_event_count'], 1)
            finally:
                session.close('test')

    def test_live_commands_generation_and_eof(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'source'
            capture = root / 'capture'
            capture.mkdir()
            process = subprocess.Popen([sys.executable, '-m', 'srtp_lekiwi.desktop_source',
                                        '--output', str(output), '--mode', 'push', '--live'],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=os.environ.copy())
            replies, frames = queue.Queue(), queue.Queue()

            def read_replies():
                for line in process.stderr:
                    try:
                        replies.put(json.loads(line))
                    except ValueError:
                        replies.put(dict(type='invalid', raw=line.decode(errors='replace')))

            threading.Thread(target=read_replies, daemon=True).start()

            def wait_reply(identifier=None, kind='reply'):
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    result = replies.get(timeout=max(.01, deadline - time.monotonic()))
                    self.assertNotEqual(result.get('type'), 'invalid', result)
                    if result.get('type') == kind and result.get('id') == identifier:
                        return result
                self.fail('Source did not acknowledge command')

            def send(identifier, action, **fields):
                process.stdin.write((json.dumps(dict(id=identifier, action=action, **fields)) + '\n').encode())
                process.stdin.flush()
                result = wait_reply(identifier)
                self.assertTrue(result['ok'], result)
                return result

            try:
                ready = wait_reply(kind='ready')
                size = ready['manifest']['frame_bytes']

                def read_frames():
                    while True:
                        value = process.stdout.read(size)
                        if not value:
                            break
                        frames.put(value)

                threading.Thread(target=read_frames, daemon=True).start()
                first = frames.get(timeout=3)
                self.assertEqual(HEADER.unpack_from(first)[2], 0)
                self.assertEqual(len(first), size)
                send('acquire', 'acquire', owner='test')
                result = send('input', 'input', owner='test', seq=0, keys=['w'], remaining_ms=150)
                self.assertEqual(result['state']['base_command'], [.06, 0., 0.])
                midpoint = result['first_sequence']
                self.assertEqual(midpoint % 2, 0)
                self.assertEqual(send('start', 'start_recording', output=str(capture), reset=True)['generation'], 1)
                self.assertEqual(send('pause', 'pause_recording')['generation'], 2)
                self.assertEqual(send('resume', 'resume_recording')['generation'], 3)
                send('stop', 'stop_recording')
                self.assertEqual(send('reset', 'reset')['generation'], 4)
                process.stdin.close()
                self.assertEqual(process.wait(timeout=5), 0)
                values = [first]
                while not frames.empty():
                    values.append(frames.get_nowait())
                headers = [HEADER.unpack_from(value) for value in values]
                self.assertEqual([value[2] for value in headers], list(range(len(headers))))
                self.assertEqual(headers[midpoint][1], 0)
                self.assertEqual(headers[midpoint][0], ready['manifest']['session'])
                self.assertTrue((capture / 'trajectory.npz').is_file())
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                for stream in (process.stdin, process.stdout, process.stderr):
                    stream.close()

    def test_split_preserves_complete_cycles_and_recordings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            a, b = root / 'a', root / 'b'
            a.mkdir()
            b.mkdir()
            original = LiveSession(a, preview=False)
            split = LiveSession(b, preview=False)
            for session, name in ((original, 'record-a'), (split, 'record-b')):
                (root / name).mkdir()
                session.start_recording(str(root / name))
            snapshots = []
            for cycle in range(180):
                action = automatic_action(np.r_[0., 29.46, 10.32, 34.46, 0., 0., 0., 0., 0.],
                                          cycle * PERIOD)
                original.tick(command=action)
                split.tick(command=action, on_snapshot=lambda s: snapshots.append(s.sim.data.time))
                for field in ('qpos', 'qvel', 'act', 'ctrl'):
                    np.testing.assert_array_equal(getattr(original.sim.data, field),
                                                  getattr(split.sim.data, field))
                self.assertEqual(original.sim.data.time, split.sim.data.time)
                self.assertEqual(original.sim.data.ncon, split.sim.data.ncon)
                for left, right in zip(original.sim.data.contact, split.sim.data.contact, strict=True):
                    self.assertEqual((left.geom1, left.geom2, left.dist),
                                     (right.geom1, right.geom2, right.dist))
                    np.testing.assert_array_equal(left.pos, right.pos)
            self.assertEqual(len(snapshots), 360)
            self.assertEqual(len(original.rows), len(split.rows))
            for (left, left_action), (right, right_action) in zip(original.rows, split.rows, strict=True):
                for name in ('state', 'object_quat'):
                    np.testing.assert_array_equal(left[name], right[name])
                self.assertEqual(left['timestamp'], right['timestamp'])
                np.testing.assert_array_equal(left_action, right_action)
            original.close('test')
            split.close('test')

    def test_portable_bundle_and_binary_sequence(self):
        with tempfile.TemporaryDirectory() as directory:
            for mode in ('push', 'grasp'):
                output = Path(directory) / mode
                session, manifest = prepare(output, mode)
                model = mujoco.MjModel.from_xml_path(str(output / 'scene.xml'))
                self.assertEqual((model.nq, model.nv, model.na),
                                 (manifest['nq'], manifest['nv'], manifest['na']))
                for name, digest in manifest['files'].items():
                    self.assertFalse(Path(name).is_absolute())
                    self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), digest)
                for element in ET.parse(output / 'scene.xml').iter():
                    if element.get('file'):
                        self.assertFalse(Path(element.get('file')).is_absolute())
                        self.assertTrue((output / element.get('file')).is_file())
                for field in ('body_pos', 'body_quat', 'geom_size', 'jnt_range', 'actuator_ctrlrange'):
                    np.testing.assert_allclose(getattr(model, field), getattr(session.sim.model, field),
                                               atol=1e-5, rtol=1e-5)
                self.assertEqual(offline(session, manifest, output), 3600)
                raw = (output / 'poses.bin').read_bytes()
                self.assertEqual(len(raw), manifest['frames'] * manifest['frame_bytes'])
                frames = []
                for index in range(manifest['frames']):
                    offset = index * manifest['frame_bytes']
                    identifier, generation, sequence, timestamp = HEADER.unpack_from(raw, offset)
                    self.assertEqual((identifier, generation, sequence), (manifest['session'], 0, index))
                    self.assertAlmostEqual(timestamp, round((index + 1) / 60 / .001) * .001, places=8)
                    values = np.frombuffer(raw, dtype='<f8', count=model.nq + model.nv + model.na,
                                           offset=offset + HEADER.size)
                    self.assertTrue(np.isfinite(values).all())
                    frames.append(values[:model.nq])
                positions = np.asarray(frames)
                self.assertGreater(np.ptp(positions[:, 0]), .02)
                self.assertLess(np.max(np.linalg.norm(positions[:, :2], axis=1)), .5)
                self.assertGreater(np.max(np.ptp(positions[:, session.sim.arm_qpos], axis=0)), .1)
                session.close('test')


if __name__ == '__main__':
    unittest.main()
