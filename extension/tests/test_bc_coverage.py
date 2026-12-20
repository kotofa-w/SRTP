import unittest

import numpy as np

from srtp_lekiwi import bc_coverage as r8


class CoverageTests(unittest.TestCase):
    def test_identical_inputs_and_labels_not_same_as_conflict(self):
        x=np.array([[0.,1.],[0.,1.],[0.,1.],[0.,1.]],dtype=np.float32)
        a=np.array([[8.,0.],[8.,0.],[11.,0.],[8.,0.]],dtype=np.float32)
        indices,dups,conflicts=r8.compact_rows(x,a,[110,110,110,111])
        np.testing.assert_array_equal(indices,[0,2,3])
        self.assertEqual(dups,{110:1}); self.assertEqual(conflicts,1)

    def test_neighborhood_uses_one_point_per_physical_group(self):
        x=np.zeros((6,16),dtype=np.float32)
        x[:,0]=[1.,.5,2.,.01,3.,4.]
        x[4,11]=.05
        phase=np.array([True,True,True,True,True,False])
        t={"x":x,"task":np.array(["t2","t2","t2","t1","t2","t2"]),"phase":phase}
        pool={110:np.array([0,1]),111:np.array([2,3]),112:np.array([4]),113:np.array([5])}
        s=np.zeros(16,dtype=np.float32)
        scale=np.ones(16)
        self.assertEqual([(i,j) for _,i,j in r8.nearest(s,t,pool,"full_phase",(scale,scale))],[(1,110),(2,111)])
        self.assertEqual(r8.nearest(s,t,pool,"full_library",(scale,scale))[0][1:],(3,111))

    def test_past_touch_does_not_see_following_sample(self):
        t=np.array([0.,.1,.2,.233,.4])
        contact=np.zeros(401,dtype=bool);contact[:200]=True
        np.testing.assert_allclose(r8.past_touch(t,contact),[-1.,-1.,1.,.835,0.])

    def test_gate_distinguishes_uncertainty_and_local_discrepancy(self):
        cal={"modes":{"full_phase":{"label_iqr_limit_mm_s":5.}},"vx_error_limit_mm_s":7.}
        x={"rated_supported":True,"label_iqr_mm_s":3.,"label_median_mm_s":51.}
        self.assertEqual(r8.classify(x,{"rated_supported":False},cal,15.),"scale_sensitive")
        self.assertEqual(r8.classify(x,{"rated_supported":True},cal,15.),"local_low_regression_discrepancy")
        self.assertEqual(r8.classify(x,{"rated_supported":True},cal,50.),"no_substantial_local_low_bias")
        y={**x,"rated_supported":False}
        self.assertEqual(r8.classify(y,y,cal,15.),"thin_full_state_support")
