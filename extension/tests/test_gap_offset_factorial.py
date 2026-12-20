import unittest

import numpy as np

from srtp_lekiwi import gap_offset_factorial as r


class FactorialTest(unittest.TestCase):
    def test_actual_support_rotation_and_unchanged_height(self):
        a=.14
        plane=np.array([[np.cos(a),0.,-np.sin(a),.34],[0.,1.,0.,0.],
                        [np.sin(a),0.,np.cos(a),-.05],[0.,0.,0.,1.]])
        plate=r.vertices(np.array([.335,0.,-.05]),plane[:3,:3],[.004,.045,.025])
        yaw=.043
        z=np.array([[np.cos(yaw),-np.sin(yaw),0.],[np.sin(yaw),np.cos(yaw),0.],[0.,0.,1.]])
        center=r.center_for(plane,plate,z,[.04]*3,-.059,.012,-.030)
        box=r.vertices(center,z,[.04]*3)
        result=r.projected_metrics(plane,plate,center,box)
        self.assertAlmostEqual(center[2],-.059)
        self.assertAlmostEqual(result["actual_gap_mm"],12.)
        self.assertAlmostEqual(result["actual_y_mm"],-30.)
        self.assertGreater(result["vertical_overlap_mm"],40.)

    def test_frozen_schedule_and_censored_arithmetic(self):
        pulse=np.stack(list(r.commands()))
        self.assertAlmostEqual(pulse[0,0],.006)
        self.assertAlmostEqual(pulse[107,0],.028)
        self.assertAlmostEqual(pulse[108,0],.022)
        self.assertTrue(np.all(pulse[-4:]==0))
        self.assertIsNone(r.ratio(1.,.9))
        self.assertEqual(r.contrasts({"near-center":10,"near-offset":None,"far-center":6,"far-offset":8}),
            {"gap_at_center":-4.,"gap_at_offset":None,"offset_at_near":None,"offset_at_far":2.,"interaction":None})

    def test_stable_contact_and_low_advance_different_from_no_touch(self):
        p=np.zeros((r.END+1,13))
        p[:,0]=p[:,3]=np.arange(r.END+1)*.01
        p[:,6]=np.arange(r.END+1)*.001
        p[:,9]=1.
        contact=np.zeros(r.END,dtype=bool)
        z={"pose_mm":p,"pulse_axes":np.eye(2),"tool_contact":contact,
           "foreign_contact":contact.copy(),"ground_contact":contact.copy(),
           "sent_commands":np.c_[np.zeros((135,6)),list(r.commands())],
           "contact_centroid_m":np.zeros(r.END)}
        miss=r.outcome(z,1)
        self.assertEqual(miss["advance_class"],"no_sustained_touch")
        self.assertIsNone(miss["post_0p5s"])
        contact[200:1200]=True
        stable=r.outcome(z,1)
        self.assertEqual(stable["fixed_pulse"]["first_tool_touch_ms"],201)
        self.assertEqual(stable["fixed_pulse"]["first_sustained_contact_confirmed_ms"],250)
        self.assertEqual(stable["advance_class"],"low_advance_with_contact")
        contact[:]=False
        contact[3500:]=True
        self.assertEqual(r.outcome(z,1)["advance_class"],"late_contact_right_censored")

    def test_difference_in_differences(self):
        initial={"near-center":30.,"near-offset":28.,"far-center":20.,"far-offset":15.}
        self.assertEqual(r.contrasts(initial),
            {"gap_at_center":-10.,"gap_at_offset":-13.,"offset_at_near":-2.,"offset_at_far":-5.,"interaction":-3.})
