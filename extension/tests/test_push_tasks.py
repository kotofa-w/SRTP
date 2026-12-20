"""Continuous-push reference, independent timing windows and one physical curved smoke run."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import mujoco
import numpy as np

from srtp_lekiwi.force_push import ForcePush
from srtp_lekiwi.push_tasks import PushObservation
from srtp_lekiwi.plate_contact import PlateContact, SAMPLE
from srtp_lekiwi.push_metrics import evaluate_push, wrap_angle
from srtp_lekiwi.push_tasks import CRITERIA, TASKS, PushTask, make_reference, recheck_case, run_case
from srtp_lekiwi.simulation import Simulation


class TaskMetricsTests(unittest.TestCase):
    def test_plate_angle_sign_limit_and_fallback(self):
        policy = ForcePush(make_reference(TASKS["T3"]), np.zeros(6))

        def correction(force, contact=True):
            obs = PushObservation(0., np.zeros(15), np.array([1., 0., 0., 0.]),
                                  np.eye(4), contact, force)
            return policy.feed_correction(obs, 0.)

        self.assertAlmostEqual(correction((1., .1)), .30 * np.arctan(.1))
        self.assertEqual(correction((1., -1.)), -.12)
        self.assertEqual(correction((1., 1.), False), 0.)
        for force in (None, (.01, .01), (-1., .1), (np.nan, .2)):
            self.assertEqual(correction(force), 0.)

    def test_current_pose_does_not_replace_last_solver_geometry(self):
        with TemporaryDirectory() as tmp:
            sim = Simulation(Path(tmp), tool="plate")
            d, m = sim.data, sim.model
            d.qvel[0] = .03
            sim.step(.001)
            cached = d.xpos.copy()
            previous_tcp = sim.tcp_pose(data=d)
            current = sim.get_observation()
            fresh = mujoco.MjData(m)
            fresh.qpos[:] = d.qpos
            mujoco.mj_forward(m, fresh)
            np.testing.assert_array_equal(current["state"][6:8], fresh.xpos[sim.base, :2])
            np.testing.assert_array_equal(current["state"][9:12], fresh.xpos[sim.object])
            np.testing.assert_array_equal(sim.tcp_pose(), sim.tcp_pose(data=fresh))
            self.assertGreater(np.linalg.norm(previous_tcp - sim.tcp_pose()), 1e-7)
            np.testing.assert_array_equal(d.xpos, cached)

    def test_plate_force_and_moment_on_cube_are_distinct_from_geometric_centering(self):
        with TemporaryDirectory() as tmp:
            sim = Simulation(Path(tmp), tool="plate")
            d, m = sim.data, sim.model
            d.qpos[sim.arm_qpos] = np.radians(sim.tool.pose[:5])
            sim.send_action([*sim.tool.pose, 0., 0., 0.])
            # Suspend the object clear of the floor to isolate the plate wrench.
            obj = m.jnt_qposadr[m.body_jntadr[sim.object]]
            d.qpos[obj:obj+3] = sim.tcp_pose()[:3, 3] + [.03998, 0., 0.]
            probe = PlateContact(sim)
            for angle in (-1, 1):
                d.qpos[sim.arm_qpos[4]] = np.radians(angle)
                mujoco.mj_forward(m, d)
                row = np.array(probe.sample(0, d.qvel), dtype=SAMPLE)
                self.assertLess(abs(row["face_offset_m"]), .0002)
                self.assertLess(angle * row["load_center_y_m"], -.039)
                self.assertGreater(row["force_world_n"][0], 0.)
                self.assertTrue(np.isnan(row["floor_cube_mu"]))
                self.assertAlmostEqual(row["plate_cube_mu"], .8)
                mujoco.mj_rnePostConstraint(m, d)
                np.testing.assert_allclose(row["force_world_n"], d.cfrc_ext[sim.object, 3:], atol=1e-10)
                np.testing.assert_allclose(row["moment_world_nm"], d.cfrc_ext[sim.object, :3], atol=1e-10)
            d.qpos[obj] += .05
            mujoco.mj_forward(m, d)
            row = np.array(probe.sample(0, d.qvel), dtype=SAMPLE)
            self.assertEqual(row["normal_load_n"], 0.)
            self.assertTrue(np.isnan(row["load_center_y_m"]) and np.isnan(row["slip_m_s"]))

    def test_friction_reports_effective_pair_values_and_solve_time_slip(self):
        with TemporaryDirectory() as tmp:
            sim = Simulation(Path(tmp), tool="plate")
            d, m = sim.data, sim.model
            d.qpos[sim.arm_qpos] = np.radians(sim.tool.pose[:5])
            sim.send_action([*sim.tool.pose, 0., 0., 0.])
            face = sim.tcp_pose()[:3, 3]
            z = d.geom_xpos[m.geom("floor").id, 2] + .03998
            d.qpos[2] += z - face[2]
            j = m.body_jntadr[sim.object]
            obj = m.jnt_qposadr[j]
            d.qpos[obj:obj+3] = [face[0]+.03998, face[1], z]
            d.qvel[m.jnt_dofadr[j]+1] = .02
            probe = PlateContact(sim)
            for nominal, plate, floor in ((.3, .8, 1.), (.7, .8, 1.), (.9, .9, 1.), (1.1, 1.1, 1.1)):
                m.geom_friction[sim.object_geom, 0] = nominal
                mujoco.mj_forward(m, d)
                row = np.array(probe.sample(0, d.qvel), dtype=SAMPLE)
                self.assertEqual(row["plate_cube_mu"], plate)
                self.assertEqual(row["floor_cube_mu"], floor)
            before = d.qvel.copy()
            sim.step(.001)
            row = np.array(probe.sample(0, before), dtype=SAMPLE)
            self.assertGreater(row["normal_load_n"], 1e-5)
            self.assertAlmostEqual(row["slip_m_s"], .02, places=8)

    def test_six_geometry_targets_and_independent_pose_orientation(self):
        origin = np.array([.44, .07])
        for name, length in (("T1", .050), ("T2", .150)):
            ref = make_reference(TASKS[name], origin)
            np.testing.assert_allclose(ref.xy[-1], origin + (length, 0), atol=1e-13)
            self.assertAlmostEqual(ref.length, length)
        for name, degrees in (("T3", 30), ("T4", 60), ("T5", 90)):
            task = TASKS[name]
            ref = make_reference(task, origin)
            a = np.radians(degrees)
            expected = origin + [task.entry_m + task.radius_m*np.sin(a) + task.exit_m*np.cos(a),
                                 task.radius_m*(1-np.cos(a)) + task.exit_m*np.sin(a)]
            np.testing.assert_allclose(ref.xy[-1], expected, atol=1e-13)
            self.assertAlmostEqual(np.degrees(ref.yaw[-1]), degrees)
        final = make_reference(TASKS["T6"], origin)
        np.testing.assert_allclose(final.xy[-1], origin + (.160, .080))
        self.assertAlmostEqual(np.degrees(final.yaw[-1]), 60)
        _, _, direction = final.at(final.length)
        self.assertAlmostEqual(np.degrees(np.arctan2(direction[1], direction[0])), 35, delta=.2)

    def test_wrapped_orientation_and_contact_window_do_not_ignore_terminal_loss(self):
        reference = make_reference(PushTask("X", "fixture", "line"))
        t = np.arange(5, dtype=float) * .002
        xy = np.c_[np.linspace(0, reference.length, 5), np.zeros(5)]
        object_quat = np.tile([1., 0., 0., 0.], (5, 1))
        contact = np.array([False, True, True, False, True, False, False, False, True], dtype=bool)
        no = np.zeros_like(contact)
        offset = np.where(contact, .002, np.nan)
        m = evaluate_push(reference, t, xy, object_quat, np.zeros((5,9)), contact=contact,
                          non_tool_contact=no, offset_m=offset, step_s=.001, active_steps=8,
                          latency_ms=np.ones(4), stop_frame=4, criteria=CRITERIA)
        section = m["contact"]
        self.assertAlmostEqual(section["fraction_since_first_until_stop"], 3 / 7)
        self.assertAlmostEqual(section["dropout_duration_s"], .004)
        self.assertAlmostEqual(section["longest_dropout_s"], .003)
        self.assertEqual(section["dropout_count"], 2)
        self.assertEqual(section["all_tool_steps"], 4)
        self.assertIn("not_settled", m["failure_reasons"])
        self.assertAlmostEqual(np.degrees(abs(wrap_angle(np.radians(-179-179)))), 2)

    def test_no_contact_never_passes(self):
        r = make_reference(TASKS["T1"])
        t = np.linspace(0, 1, 11)
        q = np.tile([1., 0., 0., 0.], (len(t), 1))
        xy = np.tile(r.xy[-1], (len(t), 1))
        count = 1000
        result = evaluate_push(r, t, xy, q, np.zeros((len(t), 9)), contact=[False]*count,
                               non_tool_contact=[False]*count, offset_m=[np.nan]*count,
                               step_s=.001, active_steps=count, latency_ms=np.ones(len(t)-1),
                               stop_frame=None, criteria=CRITERIA)
        self.assertFalse(result["passed"])
        self.assertIn("contact", result["failure_reasons"])
        self.assertIsNone(result["contact"]["dropout_duration_s"])

    def test_t3_real_tool_contact_and_lossless_metrics_recheck(self):
        with TemporaryDirectory(prefix="srtp-push-audit-") as temp:
            output = Path(temp) / "t3"
            seen = []
            def observer(sim, frame, sample):
                if frame < 2:
                    seen.append((frame, sample["timestamp"], sim.data.qpos.copy()))
            r = run_case("T3", output, seed=0, observer=observer, plate_diagnostics=True)
            self.assertEqual([item[0] for item in seen], [0, 1])
            self.assertGreater(seen[1][1], seen[0][1])
            m = r["metrics"]
            self.assertGreater(m["contact"]["all_tool_steps"], 5)
            self.assertEqual(m["contact"]["non_tool_robot_steps"], 0)
            self.assertGreater(m["measured_yaw_excursion_deg"], 15)
            self.assertGreater(m["final_xy_m"][1] - r["nominal_world_xy_m"][1], .01)
            self.assertEqual(r["object_qpos_changes_after_initialization"], 0)
            self.assertEqual(recheck_case(output), m)
            with np.load(output / "telemetry.npz", allow_pickle=False) as raw:
                self.assertEqual(raw["qpos"].dtype, np.float64)
                self.assertEqual(raw["tool_contact"].shape, (r["physics_steps"],))
                self.assertEqual(raw["qvel"].shape[0], r["frames"])
                self.assertEqual(raw["plate_contact"].shape, (r["physics_steps"],))
                np.testing.assert_allclose(raw["plate_contact"]["time_s"], np.arange(r["physics_steps"])*.001)
                np.testing.assert_allclose(raw["solver_pose_times"][1:], raw["timestamps"][1:]-.001)
                self.assertEqual(raw["solver_pose_times"][0], 0.)
                loaded = raw["plate_contact"]["normal_load_n"] > 1e-5
                self.assertTrue(loaded.any())
                self.assertTrue(np.isfinite(raw["plate_contact"]["slip_m_s"][loaded]).all())
                points, samples = raw["plate_points"], raw["plate_contact"]
                steps = points["step"]
                weights = points["normal_load_n"]
                normal = (points["force_world_n"] * points["normal_world"]).sum(axis=1)
                np.testing.assert_allclose(normal, weights, atol=1e-12)
                loads = np.bincount(steps, weights, minlength=len(samples))
                np.testing.assert_allclose(loads, samples["normal_load_n"], atol=1e-12)
                lateral = np.bincount(steps, weights * points["rear_y_m"], minlength=len(samples))
                np.testing.assert_allclose(lateral[loaded] / loads[loaded],
                                           samples["load_center_y_m"][loaded], atol=1e-12)
                torques = np.cross(points["lever_world_m"], points["force_world_n"]) + points["couple_world_nm"]
                accumulated = np.zeros_like(samples["moment_world_nm"])
                np.add.at(accumulated, steps, torques)
                np.testing.assert_allclose(accumulated, samples["moment_world_nm"], atol=1e-12)
                speed = np.linalg.norm(np.cross(points["relative_world_m_s"], points["normal_world"]), axis=1)
                integral = np.bincount(steps, speed * weights, minlength=len(samples))
                np.testing.assert_allclose(integral[loaded] / loads[loaded],
                                           samples["slip_m_s"][loaded], atol=1e-12)
                sim = Simulation(Path(temp)/"verify", tool="compliant")
                for i in (0, r["frames"]//2, -1):
                    sim.data.qpos[:] = raw["qpos"][i]
                    mujoco.mj_forward(sim.model, sim.data)
                    np.testing.assert_array_equal(raw["post_tcp_world"][i], sim.tcp_pose(data=sim.data))
                    np.testing.assert_array_equal(raw["post_states"][i,9:12], sim.data.xpos[sim.object])
                    np.testing.assert_array_equal(raw["post_object_quat"][i], sim.data.xquat[sim.object])
                self.assertAlmostEqual(m["timing"]["actual_simulated_frequency_hz"], 30., delta=.02)
            with (output / "trajectory.json").open("a") as f:
                f.write(" ")
            with self.assertRaisesRegex(ValueError, "bytes"):
                recheck_case(output)


if __name__ == "__main__":
    unittest.main()
