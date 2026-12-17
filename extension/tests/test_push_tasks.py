"""Continuous-push reference, independent timing windows and one physical curved smoke run."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from srtp_lekiwi.push_metrics import evaluate_push, wrap_angle
from srtp_lekiwi.push_tasks import CRITERIA, TASKS, PushTask, make_reference, recheck_case, run_case


class TaskMetricsTests(unittest.TestCase):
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
            r = run_case("T3", output, seed=0, observer=observer)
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
                self.assertAlmostEqual(m["timing"]["actual_simulated_frequency_hz"], 30., delta=.02)
            with (output / "trajectory.json").open("a") as f:
                f.write(" ")
            with self.assertRaisesRegex(ValueError, "bytes"):
                recheck_case(output)


if __name__ == "__main__":
    unittest.main()
