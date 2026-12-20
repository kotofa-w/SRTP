import unittest

import numpy as np

from srtp_lekiwi import slow_push_chain as r


class SlowPushChainTests(unittest.TestCase):
    def test_clip_left_held_body_commands_ignore_terminal(self):
        t=np.array([0.,.2,.4,.6])
        x=np.array([[.010,0.,2.],[.020,0.,3.],[.030,0.,4.],[400.,90.,600.]])
        result=r.integrate(t,x,np.full(4,np.pi/2.),np.eye(2),.1,.5)
        np.testing.assert_allclose(result["world_axis_distance_mm"],[0.,8.],atol=1e-12)
        self.assertAlmostEqual(result["integrated_body_yaw_deg"],1.2)
        np.testing.assert_array_equal(result["yaw_interpolation_difference_mm"],[0.,0.])

    def test_decomposes_losses_without_hiding_backward_excess(self):
        t=np.linspace(0.,1.,11)
        inp={"t":t,"s":np.zeros((11,15)),"axes":np.eye(2),
             "positions":{k:np.column_stack([t*v,0*t]) for k,v in
                          {"base":.008,"plate":.007,"cube":.008}.items()},
             "contact":np.ones(1000,dtype=bool),"applied":np.tile(np.r_[np.zeros(6),.020,0.,0.],(11,1)),
             "tcp_yaw":np.zeros(11),"cube_yaw":np.zeros(11)}
        result=r.window(inp,.25,.75)
        x={k:round(v[0],12) for k,v in result["difference_front_side_mm"].items()}
        self.assertEqual(x,{"cmd_minus_base":6.,"base_minus_plate":.5,"plate_minus_cube":-.5})
        self.assertTrue(result["slow_with_contact"])
        self.assertFalse(result["low_plate_transfer"])

    def test_clock_effect_never_rewrites_shared_prefix(self):
        a,b=(r.shot_schedule(k) for k in (12,44))
        np.testing.assert_array_equal(a[:45],b[:45])
        self.assertAlmostEqual(a[45,0],.022)
        self.assertAlmostEqual(b[45,0],.034)
        self.assertTrue(np.max(np.abs(np.diff(b,axis=0))) <= .006+1e-12)

    def test_onset_and_confirmation_no_future_window(self):
        a=np.zeros(300,dtype=bool)
        a[10:59]=True
        a[100:200]=True
        self.assertEqual(r.first_stable(a,149),(11,None))
        self.assertEqual(r.first_stable(a,150),(11,150))
        t=np.rint(np.arange(16)/30*1000)/1000
        q=np.maximum(t-0.20,0)*.020
        times=r.advanced_time(t,{"base":q},np.ones(len(t))*8.)
        self.assertAlmostEqual(times["command"],.100)
        self.assertGreaterEqual(times["base"],.333)
