"""Regression tests for wrist geometry, data identity and the legacy claw."""
import json
from pathlib import Path
import tempfile
import unittest

import mujoco
import numpy as np

from srtp_lekiwi.data import save_trajectory, trajectory_tool
from srtp_lekiwi.evaluation import evaluate
from srtp_lekiwi.learning import train
from srtp_lekiwi.live_session import LiveSession
from srtp_lekiwi.pushing import prepare_push_scene
from srtp_lekiwi.review_batch import ARRAY_KEYS, load_selection
from srtp_lekiwi.rollout import rollout
from srtp_lekiwi.simulation import Simulation
from srtp_lekiwi.tools import ToolSpec, resolve_tool


class ToolsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def test_legacy_and_invalid_config(self):
        self.assertEqual(resolve_tool().to_dict(), {'name': 'claw'})
        self.assertEqual(resolve_tool('plate').reach_m, .34)
        for invalid in ({}, {'name': 'fork'}, {'name': 'claw', 'width_m': .09},
                        {'name': 'plate', 'width': 90}, {'name': 'plate', 'height_m': -1},
                        {'name': 'plate', 'thickness_m': 0}, {'name': 'plate', 'mass_kg': float('nan')},
                        {'name': 'plate', 'friction': True}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                resolve_tool(invalid)

    def test_tcp_across_frames_and_after_motion(self):
        for name in ('claw', 'plate'):
            sim = Simulation(self.root / name, tool=name)
            self.assertEqual(prepare_push_scene(sim), [])
            np.testing.assert_allclose(sim.tcp_pose('base')[0, 3], sim.tool.reach_m, atol=.001)
            np.testing.assert_allclose(sim.data.xpos[sim.object, :2], sim.tcp_pose()[:2, 3] + [.13, 0])
            sim.send_action([18, 23, 6, 32, 31, 7, .01, .02, 14])
            sim.step(.35)
            world = sim.tcp_pose()
            np.testing.assert_allclose(world[:3, :3].T @ world[:3, :3], np.eye(3), atol=1e-12)
            self.assertAlmostEqual(np.linalg.det(world[:3, :3]), 1)
            # Independent post-integration FK. The live solver cache is one step older.
            current = mujoco.MjData(sim.model)
            current.qpos[:] = sim.data.qpos
            mujoco.mj_forward(sim.model, current)
            target = current.geom_xpos[sim.tool_geom].copy()
            if name == 'plate':
                normal = current.geom_xmat[sim.tool_geom].reshape(3, 3)[:, 0]
                np.testing.assert_allclose(normal, world[:3, 0], atol=1e-12)
                target += normal * sim.model.geom_size[sim.tool_geom, 0]
            np.testing.assert_allclose(target, world[:3, 3], atol=1e-12)
            for frame, body in [('base', sim.base), ('arm', sim.model.body('Base').id)]:
                transform = np.eye(4)
                transform[:3, :3] = current.xmat[body].reshape(3, 3)
                transform[:3, 3] = current.xpos[body]
                np.testing.assert_allclose(transform @ sim.tcp_pose(frame), world, atol=1e-12)
            with self.assertRaises(ValueError):
                sim.tcp_pose('unknown')

    def test_nondefault_plate_parameters_reach_mujoco(self):
        spec = ToolSpec('plate', .112, .06, .013, .14, .6)
        sim = Simulation(self.root, tool=spec)
        self.assertEqual(len(sim.arm_actuators), 5)
        with self.assertRaises(KeyError):
            sim.model.joint('Jaw')
        np.testing.assert_allclose(sim.model.geom_size[sim.tool_geom], [.0065, .056, .03])
        self.assertAlmostEqual(sim.model.body_mass[sim.tool_body], .14)
        self.assertAlmostEqual(sim.model.geom_friction[sim.tool_geom, 0], .6)
        action = sim.send_action({'arm_gripper.pos': 25, 'x.vel': .035})
        self.assertEqual(action.shape, (9,))
        self.assertEqual(action[5], 0)
        self.assertEqual(action[6], .035)
        sim.step()
        state = sim.get_observation()['state']
        self.assertEqual(state.shape, (15,))
        self.assertEqual(state[5], 0)

    def test_plate_does_not_silently_use_claw_modes(self):
        with self.assertRaises(ValueError):
            LiveSession(self.root, mode='grasp', tool='plate', preview=False)
        with self.assertRaisesRegex(ValueError, 'only for the claw'):
            rollout(None, self.root / 'unsupported', source='probe', tool='plate',
                    estimated_alignment=True, auto_stop=True, unload_stop=True)

    def test_start_isolated_by_tool_and_dimensions(self):
        def session(label, tool):
            folder = self.root / label
            folder.mkdir()
            return LiveSession(folder, mode='push', preview=False, tool=tool)
        original = session('original', 'plate')
        key = original.save_start()
        qpos, arm = original.load_start(key)
        np.testing.assert_array_equal(qpos, original.sim.data.qpos)
        np.testing.assert_array_equal(arm, original.sim.action[:6])
        for label, tool in [('claw', 'claw'), ('variant', ToolSpec('plate', width_m=.08))]:
            with self.assertRaises(ValueError):
                session(label, tool).load_start(key)

    def record(self, label, tool):
        file = self.root / f'{label}.npz'
        rows = [({'timestamp': i / 30, 'state': np.zeros(15), 'object_quat': [1, 0, 0, 0]},
                 np.zeros(9)) for i in range(2)]
        save_trajectory(file, rows, source='scripted', metadata={'tool': tool, 'scene': 'push'})
        return {'id': label, 'label': label, 'source': 'scripted', 'trajectory': str(file)}

    def test_tagged_record_requires_matching_json(self):
        path = Path(self.record('a', 'plate')['trajectory'])
        sidecar = path.with_suffix('.json')
        self.assertEqual(evaluate(path, self.root / 'ok.json')['tool'], ToolSpec('plate').to_dict())
        info = json.loads(sidecar.read_text(encoding='utf-8'))
        info['metadata']['tool']['width_m'] += .01
        sidecar.write_text(json.dumps(info), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'tool metadata'):
            evaluate(path, self.root / 'mismatch.json')
        sidecar.unlink()
        with self.assertRaisesRegex(ValueError, 'tool metadata'):
            evaluate(path, self.root / 'missing.json')
        with self.assertRaisesRegex(ValueError, 'tool metadata'):
            train(path, self.root / 'bc', device='cpu', steps=1)
        self.assertFalse((self.root / 'bc').exists())

    def test_renamed_original_and_contaminated_aggregate_are_rejected(self):
        record = self.record('origin', 'claw')
        original = Path(record['trajectory'])
        alias = self.root / 'alias.npz'
        for ext in ('.npz', '.json'):
            alias.with_suffix(ext).write_bytes(original.with_suffix(ext).read_bytes())
        with self.assertRaisesRegex(ValueError, 'duplicate trajectory content'):
            load_selection({'records': [record, dict(record, id='other', trajectory=str(alias))]})
        arrays, batch = load_selection({'records': [record]})
        (self.root / 'batch.json').write_text(json.dumps(dict(batch, status='completed')), encoding='utf-8')
        arrays['actions'][0, 0] = 1
        path = self.root / 'selected.npz'
        np.savez(path, **arrays)
        with self.assertRaisesRegex(ValueError, 'Aggregate disagrees.*actions'):
            train(path, self.root / 'bc', device='cpu', steps=1)
        self.assertFalse((self.root / 'bc').exists())

    def test_legacy_five_arrays_without_sidecar_remain_claw(self):
        original = Path(self.record('a', 'claw')['trajectory'])
        legacy = self.root / 'legacy.npz'
        with np.load(original, allow_pickle=False) as data:
            np.savez(legacy, **{k: data[k] for k in ARRAY_KEYS})
        self.assertEqual(evaluate(legacy, self.root / 'legacy-eval.json')['tool'], {'name': 'claw'})

    def test_mixed_selection_and_manifest_conflicts_rejected(self):
        a = self.record('a', 'plate')
        b = self.record('b', 'claw')
        c = self.record('c', ToolSpec('plate', width_m=.1))
        _, report = load_selection({'records': [a]})
        self.assertEqual(report['tool'], ToolSpec('plate').to_dict())
        for pair in ([a, b], [a, c], [dict(a, tool='claw')]):
            with self.assertRaisesRegex(ValueError, 'tool'):
                load_selection({'records': pair})
        with self.assertRaisesRegex(ValueError, 'different tool'):
            trajectory_tool({'metadata': dict(report, tool='claw')})


if __name__ == '__main__':
    unittest.main()
