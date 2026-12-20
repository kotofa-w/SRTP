import unittest
import numpy as np
from types import SimpleNamespace
from srtp_lekiwi import lane_active_teacher as r
from srtp_lekiwi import push_tasks as tasks


class LaneActiveTeacherTest(unittest.TestCase):
    def test_lateral_feedback_has_route_center_sign_and_cap(self):
        self.assertAlmostEqual(r.lateral_cue(.010),-.016)
        self.assertAlmostEqual(r.lateral_cue(-.010),.016)
        self.assertAlmostEqual(r.lateral_cue(.040),-.024)
        self.assertAlmostEqual(r.lateral_cue(-.040),.024)

    def test_active_original_release_at_current_pose(self):
        ref=tasks.make_reference(tasks.TASKS["T2"],np.zeros(2))
        for mode in r.MODES[1:]:
            teacher=r.LaneTeacher(ref,np.zeros(6),mode)
            teacher.previous=np.array([.012,-.003,1.])
            state=np.zeros(15); state[9]=.145
            obs=SimpleNamespace(state=state,object_quat=np.array([1.,0.,0.,0.]),tcp_pose=np.eye(4),tool_contact=True)
            np.testing.assert_array_equal(teacher(obs),np.zeros(9))
            self.assertTrue(teacher.stop_requested)

    def test_above_9mm_outside_original_release_even_with_signed_residual_below(self):
        ref=tasks.make_reference(tasks.TASKS["T2"],np.zeros(2))
        for mode in r.MODES[1:]:
            teacher=r.LaneTeacher(ref,np.zeros(6),mode)
            teacher.previous=np.array([.012,-.003,1.])
            state=np.zeros(15); state[9]=.149; state[10]=.0095
            obs=SimpleNamespace(state=state,object_quat=np.array([1.,0.,0.,0.]),tcp_pose=np.eye(4),tool_contact=True)
            calibrated=teacher(obs)
            self.assertFalse(teacher.stop_requested)
            self.assertTrue(np.all(np.isfinite(calibrated)))

    def test_true_heldout_group_never_reuses_dev_or_r11_reservations(self):
        a={d["seed"] for d in r.design("development")}
        b={d["seed"] for d in r.design("heldout")}
        self.assertEqual((len(a),len(b)),(2,4))
        self.assertFalse(a&(b|set(range(390,394))))
        self.assertFalse(b&set(range(390,394)))


if __name__=="__main__":
    unittest.main()
