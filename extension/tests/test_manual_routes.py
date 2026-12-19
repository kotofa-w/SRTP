"""Manual route configuration, physics independence and solver evidence."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import mujoco as mj
import numpy as np

from srtp_lekiwi.live_session import LiveSession
from srtp_lekiwi.manual_routes import ROUTE_LABELS, build_route, route_key, solved_tool_contact, tool_contact_geoms
from srtp_lekiwi.push_tasks import CRITERIA, TASKS, make_reference


class ManualRouteTests(unittest.TestCase):
    def test_exact_geometry_locked_to_actual_start_without_a_controller(self):
        with tempfile.TemporaryDirectory() as folder:
            dirs = [Path(folder) / n for n in ('route', 'reference', 'selected', 'unselected')]
            for d in dirs:
                d.mkdir()
            a, b = (LiveSession(x, mode='push', preview=False, tool='plate') for x in dirs[:2])
            start_xy = a.sim.get_observation()['state'][9:11]
            original = a.sim.data.qpos.copy()
            self.assertFalse(a.state().get('manual_route'))
            for key in list(ROUTE_LABELS)[1:]:
                a.select_manual_route(key)
                r = a.state()['manual_route']
                self.assertEqual(r['frame'], 'mujoco_world_xy_m')
                self.assertEqual(r['initial_direction'], '+world_x')
                self.assertEqual(r['goal_radius_m'], CRITERIA['endpoint_m'])
                ref = make_reference(TASKS[key], start_xy)
                np.testing.assert_array_equal(r['reference_xy_m'], ref.xy)
                np.testing.assert_array_equal(r['reference_yaw_rad'], ref.yaw)
                np.testing.assert_array_equal(a.sim.data.qpos, original)
                self.assertEqual(a.state()['manual_contact'], 'unknown')
                self.assertEqual(a.phase, 'ready')
                self.assertIsNone(a.controller)
            with self.assertRaises(ValueError):
                route_key('T6')
            saved = a.save_start('原位')
            adr = a.sim.model.jnt_qposadr[a.sim.model.body_jntadr[a.sim.object]]
            for s in (a, b):
                s.sim.data.qpos[adr:adr+2] += [.019, -.031]
                mj.mj_forward(s.sim.model, s.sim.data)
            relocated = a.sim.data.qpos.copy()
            a.select_manual_route('T4', start_id=saved)
            np.testing.assert_array_equal(a.sim.data.qpos, relocated)
            self.assertEqual(a.manual_route['origin_xy_m'], start_xy.tolist())
            self.assertEqual(a.manual_contact, 'unknown')
            # Starting without the saved preset anchors at the actual pose; no reset.
            a.start_recording(str(dirs[2]))
            b.start_recording(str(dirs[3]))
            frozen = a.state()['manual_route']
            self.assertEqual(frozen['origin_xy_m'], a.initial_state[9:11])
            self.assertNotEqual(frozen['origin_xy_m'], start_xy.tolist())
            for phase in ('recording', 'paused'):
                a.phase = phase
                with self.assertRaises(ValueError):
                    a.select_manual_route('T2')
                self.assertIs(a.state()['manual_route'], frozen)
            a.phase = 'recording'
            for i in range(9):
                for session in (a, b):
                    action = session.sim.action.copy()
                    action[6] = .02
                    session.tick(command=action)
                np.testing.assert_array_equal(a.sim.data.qpos, b.sim.data.qpos)
                np.testing.assert_array_equal(a.sim.data.qvel, b.sim.data.qvel)
            self.assertIs(a.state()['manual_route'], frozen)
            self.assertEqual(a.phase, 'recording')
            self.assertEqual(a.state()['manual_contact'], 'unloaded')
            for session in (a, b):
                session.stop_recording()
            self.assertEqual(json.loads((dirs[2]/'trajectory.json').read_text())['metadata']['demonstration_route'], frozen)
            self.assertNotIn('demonstration_route', json.loads((dirs[3]/'trajectory.json').read_text())['metadata'])
            with np.load(dirs[2]/'trajectory.npz') as one, np.load(dirs[3]/'trajectory.npz') as two:
                for n in ('states', 'actions', 'timestamps', 'object_quat'):
                    np.testing.assert_array_equal(one[n], two[n])
            # Same saved start, second capture; restored XY must win over displaced preview.
            another = Path(folder)/'selected-start'
            another.mkdir()
            a.start_recording(str(another), start_id=saved)
            self.assertEqual(a.recording_route['origin_xy_m'], start_xy.tolist())
            self.assertEqual(a.recording_start_id, saved)
            self.assertEqual(a.manual_contact, 'unknown')
            self.assertEqual(tool_contact_geoms(a.sim), {a.sim.tool_geom})
            a.stop_recording()
            a.select_manual_route(None)
            self.assertNotIn('manual_route', a.state())

    def test_solver_load_not_pair_geometry_or_base_collision(self):
        m = mj.MjModel.from_xml_string('''
            <mujoco><worldbody>
              <geom name="tool" type="sphere" size=".04" pos="0 0 .1"/>
              <geom name="base" type="sphere" size=".04" pos=".5 0 .1"/>
              <body pos=".075 0 .1"><freejoint/>
                <geom name="cube" type="sphere" size=".04" mass=".1"/>
              </body>
            </worldbody></mujoco>''')
        d = mj.MjData(m)
        g = m.geom('tool').id
        s = SimpleNamespace(model=m, data=d, object_geom=m.geom('cube').id,
                            tool=SimpleNamespace(profile=SimpleNamespace(gripper=True)))
        mj.mj_step(m, d)
        self.assertEqual(solved_tool_contact(s, {g}), 'loaded')
        self.assertEqual(solved_tool_contact(s, set()), 'unknown')
        def zero(_model, _data, _i, out):
            out[:] = 0
        with patch.object(mj, 'mj_contactForce', side_effect=zero):
            self.assertEqual(solved_tool_contact(s, {g}), 'unloaded')
        d.qpos[:3] = [.575, 0, .1]; d.qvel[:] = 0
        mj.mj_step(m, d)
        self.assertGreater(d.ncon, 0)
        self.assertEqual(solved_tool_contact(s, {g}), 'unloaded')

    def test_loaded_wrong_plate_edges_stay_out_of_effective_contact(self):
        m = mj.MjModel.from_xml_string('''<mujoco><option gravity="0 0 0"/>
          <worldbody><geom name="plate" type="box" size=".01 .045 .025" pos="0 0 .1"/>
          <body><freejoint/><geom name="cube" type="sphere" size=".025" mass=".1"/></body></worldbody>
        </mujoco>''')
        d = mj.MjData(m)
        g = m.geom('plate').id
        s = SimpleNamespace(model=m, data=d, object_geom=m.geom('cube').id,
                            tool_geom=g, tool=SimpleNamespace(profile=SimpleNamespace(gripper=False)))
        force = np.empty(6)
        for pose, expected in [([.033, 0, .1], 'loaded'), ([-.033, 0, .1], 'unloaded'),
                               ([0, .068, .1], 'unloaded')]:
            mj.mj_resetData(m, d)
            d.qpos[:3] = pose
            mj.mj_step(m, d)
            self.assertGreater(d.ncon, 0)
            mj.mj_contactForce(m, d, 0, force)
            self.assertGreater(force[0], 1e-5)
            self.assertEqual(solved_tool_contact(s, {g}), expected)

    def test_live_real_model_positive_effective_contact_all_tools(self):
        with tempfile.TemporaryDirectory() as t:
            for tool in ('claw', 'plate', 'compliant'):
                with self.subTest(tool=tool):
                    p = Path(t)/tool
                    p.mkdir()
                    s = LiveSession(p, mode='push', tool=tool, preview=False)
                    s.select_manual_route('T2')
                    self.assertEqual(s.state()['manual_contact'], 'unknown')
                    found = False
                    for _ in range(180):
                        command = s.sim.action.copy()
                        command[6] = .045
                        s.tick(command=command)  # synthetic input, not a human demonstration
                        if s.state()['manual_contact'] == 'loaded':
                            found = True
                            break
                    self.assertTrue(found)
                    self.assertEqual(s.phase, 'ready')
                    self.assertIsNone(s.controller)

    def test_native_route_render_geometry_and_request_within_cap(self):
        scripts = Path(__file__).resolve().parents[2]/'scripts'
        with patch.object(sys, 'path', [str(scripts), *sys.path]):
            import desktop_route_overlay as o
            from desktop_cpu_transport import request_frame
        ref = make_reference(TASKS['T5'], (.47, -.08))
        packet = dict(xy=ref.xy.tolist(), z=0., radius=.02)
        payload = request_frame(1, 0., np.zeros(100), [0., -20., 1.], route=packet)
        self.assertLess(len(payload), 32*1024)
        route, ring = o.prepare_overlay(json.loads(payload)['route'])
        np.testing.assert_array_equal(route[:, :2], ref.xy)
        np.testing.assert_allclose(np.linalg.norm(ring[:, :2] - ref.xy[-1], axis=1), .02)
        model = mj.MjModel.from_xml_string(
            '<mujoco><worldbody><geom type="sphere" size=".1"/></worldbody></mujoco>')
        scene = mj.MjvScene(model, maxgeom=300)
        state = mj.MjData(model)
        camera = mj.MjvCamera()
        camera.azimuth, camera.elevation, camera.distance = 125, -23, .94
        camera.lookat[:] = route[-1]
        mj.mj_forward(model, state)
        mj.mjv_updateScene(model, state, mj.MjvOption(), None, camera, mj.mjtCatBit.mjCAT_ALL, scene)
        before = scene.ngeom
        np.testing.assert_allclose(o.project_pixels(scene, route[-1], 640, 410), [[320,205]], atol=1e-4)
        # Hidden overlay must not even require a GL context, or append a scene geometry.
        o.draw_overlay(mj.MjrRect(0,0,640,410), scene, None)
        self.assertEqual(scene.ngeom, before)
        self.assertEqual(model.ngeom, 1)
        self.assertEqual(o.prepare_overlay(dict(xy=ref.xy.tolist(), z=float('nan'), radius=.02)), None)
        self.assertEqual(o.prepare_overlay(None), None)
        aim=np.array([.06, 0., .05])
        np.testing.assert_array_equal(o.route_camera_shift(aim, None), np.zeros(3))
        self.assertLessEqual(np.linalg.norm(o.route_camera_shift(aim, (route,ring))), .24 + 1e-12)
