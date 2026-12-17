import tempfile
import unittest
from pathlib import Path

import numpy as np

from srtp_lekiwi.vision_benchmark import Calibration, CORNERS, MARKER_ID, MARKER_M, Pinhole, Tracker
from srtp_lekiwi.vision_shadow_optimization import DirectFloorTracker, compare_pairs, in_steady, render_scene, truth_pose


class ScopeTests(unittest.TestCase):
    def test_fixed_steady_window(self):
        values=[0.999,1.,4.999,5.,5.799,5.8,6.199,6.2,18.4,18.401]
        self.assertEqual([in_steady(x) for x in values],[False,True,True,False,False,False,False,True,True,False])

    def test_pairing_preserves_both_coverage_and_matching_subset(self):
        x={'frames':[{'frame':0,'errors':[1.,2.]},{'frame':12,'errors':[2.,4.]},{'frame':24,'errors':None}]}
        y={'frames':[{'frame':0,'errors':[2.,3.]},{'frame':12,'errors':None},{'frame':24,'errors':[6.,7.]}]}
        m=compare_pairs(x,y)
        self.assertEqual(m['attempts'],3)
        self.assertEqual((m['reference_detected'],m['candidate_detected'],m['paired_both_detected']),(2,2,1))
        self.assertEqual(m['p95_delta_candidate_vs_reference'],[1.,1.])
        with self.assertRaises(ValueError):
            compare_pairs(x,{'frames':y['frames'][1:]})

    def test_truth_coordinates_audit_only(self):
        q=np.r_[1.,2.,0.,np.sqrt(.5),0.,0.,np.sqrt(.5)]
        self.assertAlmostEqual(truth_pose(q,0).yaw_rad,np.pi/2)

    def test_direct_floor_matches_old_floor_from_same_corners(self):
        pinhole=Pinhole(560,420)
        transform=np.eye(4)
        transform[:3,:3]=np.diag([1.,-1.,-1.])
        transform[2,3]=.70
        cal=Calibration(pinhole,transform,0.)
        centre=pinhole.K[:2,2]
        uv=centre + ((CORNERS*MARKER_M) @ np.diag([1.,-1.])) * (pinhole.K[0,0]/.72)
        # Reuse the same synthetic corner measurements for a calculation test.
        rgb=np.zeros((420,560,3),dtype=np.uint8)
        old,new=Tracker(),DirectFloorTracker()
        old._detect=new._detect=lambda rgb,p:{MARKER_ID:uv}
        expected=old.measure(rgb,cal)[1]
        self.assertIsNotNone(expected)
        self.assertEqual(new.estimate(rgb,cal),expected)

    def test_render_scene_does_not_mutate_physics_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            scene=out/'original.xml'
            source=b'<mujoco><visual><quality offsamples="4"/></visual></mujoco>'
            scene.write_bytes(source)
            copied=render_scene(scene,out,0)
            self.assertEqual(scene.read_bytes(),source)
            self.assertNotEqual(copied,scene)
            self.assertIn(b'offsamples="0"',copied.read_bytes())
            self.assertEqual(render_scene(scene,out,None),scene)


if __name__=='__main__':
    unittest.main()
