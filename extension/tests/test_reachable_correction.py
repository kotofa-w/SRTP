import unittest
from types import SimpleNamespace

import numpy as np

from srtp_lekiwi import reachable_correction as r


class ReachableTest(unittest.TestCase):
    def test_staged_case_design_has_equal_offsets_and_whole_group_split(self):
        a=r.case_design("train")
        correct=[x for x in a if x["role"]=="correction"]
        ordinary=[x for x in a if x["role"]=="ordinary"]
        self.assertEqual(len(correct),8)
        self.assertEqual(len(ordinary),8)
        self.assertTrue(all(x["cell"]==["near","normal"] for x in ordinary))
        self.assertEqual({x["seed"] for x in correct},{x["seed"] for x in ordinary})
        self.assertFalse({x["seed"] for x in ordinary}&{x["seed"] for x in r.case_design("heldout")})

    def test_body_request_does_not_read_tcp_or_contact_and_uses_real_history(self):
        d=np.zeros(15); d[10]=.010
        self.assertAlmostEqual(r.prep_request(66,.003,d,"slow")[0],.012)
        self.assertAlmostEqual(r.prep_request(66,.003,d,"normal")[0],.028)
        self.assertAlmostEqual(r.prep_request(66,.003,d,"slow")[1],.014)
        self.assertAlmostEqual(r.prep_request(65,.003,d,"normal")[0],.095)

    def test_admission_includes_real_base_action_phase(self):
        t=np.rint(np.arange(200)/30.*1000).astype(int)/1000
        t0=t[90]
        s=np.zeros((len(t),15))
        s[:,6]=.003*t
        s[:,9]=.035+.004*(t-t0)
        s[:,7]=0.
        s[:,10]=.014
        a=np.tile(np.r_[np.zeros(6),.012,0.,0.],(len(t),1))
        q={"timestamps":t,"states":s,"actions":a,"reference_xy":np.array([[0.,0.],[.15,0.]]),
           "tool_contact":np.ones(6700,dtype=bool),"non_tool_contact":np.zeros(6700,dtype=bool)}
        z={"handoff":90,"geometry":{"frame":90,"lateral_overlap_mm":65.,"object_yaw_minus_plate_deg":1.},
           "side":1,"cell":["offset","slow"]}
        y={"active_steps":6600}
        self.assertTrue(r.admission(q,z,y)["qualified"])
        a[:,6]=.028
        self.assertFalse(r.admission(q,z,y)["criteria"]["applied_history"])

    def test_no_handoff_is_missing_not_forged_data(self):
        self.assertEqual(r.admission(None,{"handoff":None},None),
                         {"qualified":False,"criteria":{"reached":False}})
