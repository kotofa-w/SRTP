"""Pixel-to-world validation; set MUJOCO_GL=egl for headless integration tests."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

HAS_ARUCO = hasattr(getattr(cv2, 'aruco', None), 'ArucoDetector')
if HAS_ARUCO:
    from srtp_lekiwi.vision_benchmark import CAMERA, Pinhole, Pose, RenderRig, Tracker, pose_error


@unittest.skipUnless(HAS_ARUCO, 'Requires OpenCV with ArUco')
class VisionInputs(unittest.TestCase):
    def test_angle_wrap_and_metric_units(self):
        a = Pose(.01, 0., np.deg2rad(179))
        b = Pose(.01, .01, np.deg2rad(-179))
        np.testing.assert_allclose(pose_error(a, b), [10., 2.], atol=1e-10)

    def test_invalid_pinhole(self):
        for options in ({'width': 0}, {'height': -1}, {'fovy_deg': 180}, {'fovy_deg': float('nan')}):
            with self.assertRaises(ValueError):
                Pinhole(**options)

    def test_no_board_or_bad_dimensions_is_not_a_calibration(self):
        tracker = Tracker()
        for image in (np.full((480, 640, 3), 255, np.uint8), np.zeros((480, 640), np.uint8)):
            with self.assertRaises(ValueError):
                tracker.calibrate(image)


@unittest.skipUnless(HAS_ARUCO and (os.getenv('MUJOCO_GL') in ('egl', 'osmesa')
                     or os.getenv('DISPLAY') or os.name == 'nt'), 'Requires MuJoCo OpenGL and OpenCV ArUco')
class VisionRendering(unittest.TestCase):
    def test_real_rendered_corners_recover_orientation_and_reject_loss(self):
        from srtp_lekiwi.kinematics import world_camera_pose
        from srtp_lekiwi.pushing import prepare_push_scene
        from srtp_lekiwi.simulation import Simulation

        with TemporaryDirectory() as work:
            sim = Simulation(Path(work), tool='compliant')
            prepare_push_scene(sim)
            qpos = sim.data.qpos.copy()
            source = qpos.copy()
            rig = RenderRig(Path(work) / 'scene.xml', Pinhole(), camera_xyz=(.55, -.27, .73))
            try:
                tracker = Tracker()
                addr = sim.model.jnt_qposadr[sim.model.body_jntadr[sim.object]]
                # No target tag visible during extrinsic calibration.
                qpos[addr] = 2.
                negative = rig.render(qpos)
                cal = tracker.calibrate(negative)
                exact = world_camera_pose(rig.model, rig.data, CAMERA, axes='opencv')
                np.testing.assert_allclose(cal.T_world_camera, exact, atol=.012)
                self.assertLess(cal.rms_px, 1.5)
                for x, y, degrees in ((.5, 0., 0.), (.57, -.10, -90.), (.61, .08, 90.),
                                      (.44, .09, 178.), (.51, -.06, -42.)):
                    with self.subTest(degrees=degrees):
                        yaw = np.deg2rad(degrees)
                        qpos[addr:addr + 7] = [x, y, -.06, np.cos(yaw / 2), 0., 0., np.sin(yaw / 2)]
                        measurement = tracker.estimate(rig.render(qpos), cal)
                        self.assertIsNotNone(measurement)
                        mm, angle = pose_error(measurement, Pose(x, y, yaw))
                        self.assertLess(mm, 2.)
                        self.assertLess(angle, 2.)
                self.assertIsNone(tracker.estimate(rig.render(qpos, occluded=True), cal))
                self.assertIsNone(tracker.estimate(negative, cal))
                self.assertIsNotNone(tracker.estimate(rig.render(qpos), cal))
                # A bottom edge, not the entire base, now touches the floor.
                pitch = np.deg2rad(12.)
                z = -.1 + .04 * (np.cos(pitch) + np.sin(pitch))
                qpos[addr:addr + 7] = [.51, 0., z, np.cos(pitch / 2), 0., np.sin(pitch / 2), 0.]
                corrected, flat = tracker.measure(rig.render(qpos), cal)
                exact = Pose(.51, 0., 0.)
                self.assertLess(pose_error(corrected, exact)[0], 3.)
                self.assertGreater(pose_error(flat, exact)[0], 6.)
                np.testing.assert_array_equal(sim.data.qpos, source)
            finally:
                rig.close()
