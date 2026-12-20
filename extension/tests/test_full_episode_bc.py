import unittest
import numpy as np
from srtp_lekiwi import full_episode_bc as r


def near_fixture():
    n=382
    s=np.zeros((n,15)); s[:,9]=.145; a=np.zeros((n,9));a[:340,6]=.020
    q={"timestamps":np.arange(n)/30,"states":s,"actions":a,
       "reference_xy":np.array([[0.,0.],[.15,0.]]),"reference_yaw":np.zeros(2),
       "object_quat":np.tile([1.,0.,0.,0.],(n,1)),"tool_contact":np.ones(12700,dtype=bool)}
    return q,{"release_control_frame":None,"max_active_frames":354,"active_steps":11800}


class FullEpisodeTest(unittest.TestCase):
    def test_common_and_distinct_teacher_roles_fixed_budget(self):
        train=list(r.design("training")); verify=list(r.design("heldout"))
        self.assertEqual(len(train),24); self.assertEqual(len(verify),16)
        for m in r.MODES[1:]:
            self.assertEqual(len([i for i in train if i["role"] in ("common",m)]),16)
        self.assertFalse({i["seed"] for i in train}&{i["seed"] for i in verify})
        self.assertEqual({i["bias_mm"] for i in verify},{3.,14.})

    def test_sustained_low_speed_near_goal_is_only_observed_through_actual_active_frames(self):
        q,p=near_fixture()
        m=r.near_zero(q,p,105)
        self.assertTrue(m["observed"])
        self.assertEqual(m["frame"],340)
        self.assertEqual(m["lead_frames"],14)

    def test_zero_issued_by_runner_never_counts(self):
        q,p=near_fixture()
        q["actions"][:354,6]=.020
        self.assertFalse(r.near_zero(q,p,105)["observed"])
        p["release_control_frame"]=352
        with self.assertRaises(ValueError): r.near_zero(q,p,105)

    def test_low_speed_away_from_target_is_not_success(self):
        q,p=near_fixture();q["states"][:,9]=.128
        m=r.near_zero(q,p,105)
        self.assertFalse(m["observed"])
        self.assertTrue(m["command_near_zero_without_target_gate"])


if __name__=="__main__":
    unittest.main()
