import unittest
import numpy as np
from srtp_lekiwi import active_teacher_stop as r11


def sample(k=300,x=.144,touch=True):
    f=354 if k is None else k
    dt=np.rint(np.arange(f+28)/30.*1000).astype(int)
    q={"timestamps":dt/1000.,"actions":np.zeros((len(dt),9)),
       "states":np.zeros((len(dt),15)), "tool_contact":np.full(dt[-1],touch,dtype=bool),
       "object_quat":np.tile([1.,0.,0.,0.],(len(dt),1)),
       "reference_xy":np.array([[0.,0.],[.15,0.]]),"reference_yaw":np.array([0.,0.])}
    q["states"][:,9]=x
    q["actions"][:f-(0 if k is None else 1),6]=.015
    p={"release_control_frame":k,"max_active_frames":354,"metrics":{"requested_stop_frame":k},
       "active_steps":int(dt[f])}
    return q,p,{"handoff":100}


class ActiveTeacherStopTest(unittest.TestCase):
    def test_true_zero_precedes_runner_settle_and_not_leave_contact(self):
        q,p,s=sample()
        m=r11.stop_receipt(q,p,s)
        self.assertTrue(m["active"])
        self.assertEqual(m["predicate_frame"],299)
        self.assertEqual(m["release_control_frame"],300)
        self.assertEqual(m["tail_physics_steps"],900)
        self.assertTrue(m["tail_all_touch"])
    def test_no_event_at_time_limit_or_final_short_horizon(self):
        for k in (None,350):
            q,p,s=sample(k)
            self.assertFalse(r11.stop_receipt(q,p,s)["active"])
    def test_same_position_not_enough_if_still_actuated_or_lateral_error(self):
        q,p,s=sample()
        q["states"][:,10]=.011
        self.assertFalse(r11.stop_receipt(q,p,s)["active"])
        q["states"][:,10]=0.
        q["actions"][-2,6]=.002
        self.assertFalse(r11.stop_receipt(q,p,s)["active"])
    def test_no_overlap_of_registered_physical_groups(self):
        a=list(r11.design("development")); b=list(r11.design("heldout"))
        self.assertEqual((len(a),len(b)),(8,16))
        self.assertFalse({x["seed"] for x in a}&{x["seed"] for x in b})
        self.assertEqual({x["bias_mm"] for x in a+b},{3.,14.})


if __name__=="__main__":
    unittest.main()
