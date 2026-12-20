from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import mujoco
import numpy as np

from srtp_lekiwi.kinematics import (Kinematics, invert_transform, predict_planar_base,
                                    rotation_error, world_camera_pose)
from srtp_lekiwi.pushing import prepare_push_scene
from srtp_lekiwi.simulation import Simulation
from srtp_lekiwi.tool_mjcf import COMPRESSION_JOINT
from srtp_lekiwi.tools import configure_tool


class KinematicsTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def sim(self, tool, run='test'):
        sim = Simulation(self.root / run, tool=tool)
        prepare_push_scene(sim)
        return sim

    def test_fk_all_tools_matches_exact_live_forward_without_moving_data(self):
        for tool in ('claw', 'plate', 'compliant'):
            with self.subTest(tool=tool):
                sim = self.sim(tool, tool)
                addr = sim.model.jnt_qposadr[sim.arm_joint_ids][:5]
                sim.data.qpos[addr] += [.1, -.06, .04, .08, .16]
                sim.data.qpos[:2] += [.031, -.087]
                if tool == 'compliant':
                    sim.data.qpos[sim.model.joint(COMPRESSION_JOINT).qposadr[0]] = .006
                mujoco.mj_forward(sim.model, sim.data)
                k = Kinematics(sim)
                before = sim.data.qpos.copy(), sim.data.qvel.copy(), sim.data.ctrl.copy(), sim.data.time
                for frame in ('world', 'base', 'arm'):
                    np.testing.assert_array_equal(k.forward(reference=frame), sim.tcp_pose(frame))
                k.solve(k.forward()[:3, 3] + [.01, -.01, .01])
                np.testing.assert_array_equal(before[0], sim.data.qpos)
                np.testing.assert_array_equal(before[1], sim.data.qvel)
                np.testing.assert_array_equal(before[2], sim.data.ctrl)
                self.assertEqual(before[3], sim.data.time)

    def test_mount_camera_goal_frames_are_consistent(self):
        tool = configure_tool('compliant', profile_updates={'mount_xyz_m':[.005, -.007, .009],
                                                              'mount_rpy_deg':[5., 10., -8.]})
        sim = self.sim(tool)
        k = Kinematics(sim)
        goal = np.eye(4)
        goal[:3, 3] = [.5, .12, sim.object_start_z]
        frames = k.frames(camera='front', goal=goal)
        self.assertEqual(set(frames), {'world', 'base', 'arm', 'wrist', 'mount', 'tcp', 'object', 'target', 'camera'})
        np.testing.assert_allclose(invert_transform(frames['wrist']) @ frames['mount'], k.wrist_to_mount,
                                   atol=5e-15)
        np.testing.assert_allclose(frames['mount'][:3, 3],
                                   frames['wrist'][:3, :3] @ [.005, -.007, .009] + frames['wrist'][:3, 3],
                                   atol=5e-15)
        np.testing.assert_allclose(k.transform('target','camera',camera='front',goal=goal),
                                   invert_transform(frames['camera']) @ goal, atol=5e-15)
        opengl = world_camera_pose(k.model, k.work, 'front', axes='opengl')
        np.testing.assert_allclose(frames['camera'], opengl @ np.diag([1,-1,-1,1]), atol=5e-15)
        self.assertAlmostEqual(float(np.linalg.det(frames['camera'][:3, :3])), 1., places=10)
        self.assertNotIn('target', k.frames())
        with self.assertRaisesRegex(ValueError,'No camera'):
            k.frames(camera='undeclared')
        with self.assertRaisesRegex(ValueError,'pose was not supplied'):
            k.transform('target','camera')

    def test_jacobian_is_tcp_derivative_not_wrist_shorthand(self):
        tools = ('claw', 'plate', configure_tool('compliant', profile_updates={'tcp_offset_m':[.004,.006,.002]}))
        for i, tool in enumerate(tools):
            k = Kinematics(self.sim(tool, str(i)))
            q = k.joint_positions + [.14,.07,-.11,.09,.13]
            columns = []
            step = 1e-6
            for j in range(5):
                d = step * np.eye(5)[j]
                plus, minus = k.forward(q+d, reference='arm'), k.forward(q-d, reference='arm')
                columns.append(np.r_[(plus[:3,3]-minus[:3,3]), rotation_error(plus[:3,:3], minus[:3,:3])] / (2*step))
            np.testing.assert_allclose(k.jacobian(q,reference='arm'), np.column_stack(columns), atol=6e-7)

    def test_pose_position_and_impossible_target_respect_limits(self):
        k = Kinematics(self.sim('plate'))
        q = k.joint_positions
        goal = k.forward(q+[.13,-.17,.1,.1,-.18])
        reached = k.solve(goal[:3,3], goal[:3,:3], q=q)
        self.assertTrue(reached.converged, reached)
        self.assertLess(reached.position_error_m, 1e-4)
        self.assertLess(reached.orientation_error_rad, .006)
        simple = k.solve(goal[:3,3], q=q)
        self.assertTrue(simple.converged, simple)
        self.assertIsNone(simple.orientation_error_rad)
        rejected = k.solve([2.,1.,1.],q=q,max_iterations=40)
        self.assertFalse(rejected.converged)
        self.assertGreater(rejected.position_error_m, .8)
        self.assertTrue(np.all(rejected.q_rad >= k.limits[:,0]))
        self.assertTrue(np.all(rejected.q_rad <= k.limits[:,1]))
        self.assertEqual(k.diagnose(k.limits[:,0]).near_limit, tuple(k.model.joint(i).name for i in k.ids))
        zero = np.zeros(5)
        self.assertFalse(k.diagnose(zero).singular)
        # Make the projected shoulder–elbow and elbow–wrist offsets collinear.
        k.forward(zero)
        p = k.work.xanchor[k.ids]
        axis = k.work.xaxis[k.ids[2]]
        upper, forearm = p[2] - p[1], p[3] - p[2]
        upper -= axis * (axis @ upper)
        forearm -= axis * (axis @ forearm)
        elbow = -np.arctan2(axis @ np.cross(upper, forearm), upper @ forearm)
        singular = zero.copy()
        singular[2] = elbow
        self.assertTrue(k.limits[2,0] < elbow < k.limits[2,1])
        self.assertTrue(k.diagnose(singular).singular)
        self.assertEqual(k.diagnose(singular).rank, 4)

    def test_compensating_nonzero_base_yaw_and_translation_preserves_world_tcp_prediction(self):
        k = Kinematics(self.sim('compliant'))
        before = k.forward()
        base = k.frames()['base']
        velocity = [.06, -.027, .35]
        dt = .183
        result = k.compensate(before, velocity, dt)
        self.assertTrue(result.converged)
        moved = predict_planar_base(base,velocity,dt)
        np.testing.assert_allclose(k.transform('base','world',base_pose=moved),moved,atol=1e-9)
        dead = k.forward(base_pose=moved)
        fixed = k.forward(result.q_rad,base_pose=moved)
        self.assertGreater(np.linalg.norm(dead[:3,3]-before[:3,3]),.01)
        self.assertLess(np.linalg.norm(fixed[:3,3]-before[:3,3]), .0001)
        s = predict_planar_base(np.eye(4),[.1,0.,0.],.2)
        np.testing.assert_allclose(s[:3,3],[.02,0.,0.],atol=1e-15)
        with self.assertRaisesRegex(ValueError,'Prediction interval'):
            predict_planar_base(base,velocity,1.)

    def test_compensation_requires_world_target_on_translated_stationary_base(self):
        sim = self.sim('plate')
        k = Kinematics(sim)
        sim.data.qpos[k.base_qpos:k.base_qpos + 2] += [.031, -.087]
        mujoco.mj_forward(sim.model, sim.data)
        target = sim.tcp_pose('world')
        for options in ({}, {'reference': 'world'}):
            result = k.compensate(target, np.zeros(3), .033, keep_orientation=True, **options)
            self.assertTrue(result.converged, result)
            actual = k.forward(result.q_rad, reference='world')
            residual = np.linalg.norm(actual[:3, 3] - target[:3, 3])
            self.assertLess(residual, 1e-9)
            self.assertAlmostEqual(result.position_error_m, residual, places=10)
        for reference in ('base', 'arm'):
            with self.subTest(reference=reference), self.assertRaisesRegex(ValueError, 'world'):
                k.compensate(target, np.zeros(3), .033, reference=reference)

    def test_workspace_samples_are_seeded_and_inside_bounds(self):
        k = Kinematics(self.sim('claw'))
        q1, xyz1 = k.workspace(32, seed=451)
        q2, xyz2 = k.workspace(32, seed=451)
        np.testing.assert_array_equal(q1,q2)
        np.testing.assert_array_equal(xyz1,xyz2)
        self.assertTrue(np.all(q1>=k.limits[:,0]))
        self.assertTrue(np.all(q1<=k.limits[:,1]))
        for i in (0,8,31):
            np.testing.assert_array_equal(xyz1[i],k.forward(q1[i],reference='arm')[:3,3])
        self.assertGreater(float(np.ptp(xyz1[:,0])), .25)
