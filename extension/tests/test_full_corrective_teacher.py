import unittest

import numpy as np

from srtp_lekiwi import full_corrective_teacher as teacher


class FullCorrectiveTeacherTest(unittest.TestCase):
    def test_guide_does_not_turn_back_at_or_beyond_endpoint(self):
        for x in (0.145, 0.15, 0.17):
            residual, heading = teacher.world_guide(np.array([x,.001]),np.zeros(2),
                                                     np.array([1.,0.]),np.array([.15,0.]))
            self.assertAlmostEqual(residual,.15-x)
            self.assertLess(abs(heading),.04)
    def test_world_cap_cannot_change_lateral_or_suppress_withdrawal(self):
        axis=np.array([1.,0.])
        np.testing.assert_allclose(teacher.cap_tip_forward(np.array([.09,.02]),axis,.01),[.026,.02])
        np.testing.assert_allclose(teacher.cap_tip_forward(np.array([.09,.02]),axis,-.01),[0.,.02])
        np.testing.assert_allclose(teacher.cap_tip_forward(np.array([-.02,.02]),axis,-.01),[-.02,.02])
    def test_heldout_has_frozen_new_mirrored_physical_groups(self):
        a=list(teacher.design("development")); b=list(teacher.design("heldout"))
        self.assertEqual(len(a),8); self.assertEqual(len(b),16)
        self.assertFalse({r["seed"] for r in a} & {r["seed"] for r in b})
        self.assertEqual({r["bias_mm"] for r in a+b},{3.,14.})
    def test_gate_cannot_substitute_pose_error_or_override_near_regression(self):
        rows=[]
        for d in teacher.design("development"):
            for mode in ("original","aligned"):
                rows.append({"id":teacher.key(d,mode),"spec":{**d,"mode":mode},"qualification":{"qualified":True},
                             "metrics":{"passed": d["cell"][0]=="near" or mode=="aligned",
                                        "contact":{"non_tool_robot_steps":0}}})
        self.assertTrue(teacher.gate(rows,"aligned","development")["passed"])
        rows[1]["metrics"]["passed"]=False # first aligned near
        self.assertFalse(teacher.gate(rows,"aligned","development")["passed"])
        rows[1]["metrics"]["passed"]=True
        rows[-1]["metrics"]["contact"]["non_tool_robot_steps"]=1
        self.assertFalse(teacher.gate(rows,"aligned","development")["passed"])
        rows[-1]["metrics"]["contact"]["non_tool_robot_steps"]=0
        rows[-1]["qualification"]["qualified"]=False
        self.assertFalse(teacher.gate(rows,"aligned","development")["passed"])


if __name__=="__main__":
    unittest.main()
