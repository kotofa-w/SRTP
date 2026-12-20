import tempfile
import unittest
from pathlib import Path

import numpy as np

from srtp_lekiwi import contact_mirror_study as study
from srtp_lekiwi import flow_closed_loop as first
from srtp_lekiwi import flow_terminal_stop as second
from srtp_lekiwi import flow_offline as offline
from srtp_lekiwi import push_tasks as tasks


class ContactMirrorStudyTest(unittest.TestCase):
    def test_exact_current_gap_and_progress_is_causal(self):
        t = np.array([0.,.10,.20,.30,.40])
        s = np.zeros((len(t), 15))
        s[:,9] = [.095,.092,.096,.124,.1]
        quaternion = np.array([[1.,0.,0.,0.]] * len(t))
        ref = np.array([[0.,0.],[.1,0.]])
        cal = dict(base_to_tcp_center_xy_m=[.055,0.],base_to_tcp_lateral_xy=[0.,1.],
                   plate_width_m=.09,cube_side_m=.08)
        g, speed, proxy = study.position_proxies(t,s,quaternion,ref,cal)
        np.testing.assert_allclose(g,[0.,0.,1.,29.,5.],atol=1e-9)
        self.assertFalse(proxy[0])
        self.assertFalse(proxy[1])
        self.assertTrue(proxy[2])
        self.assertAlmostEqual(speed[2],.005)
        for full, short in zip((g,speed,proxy),study.position_proxies(t[:3],s[:3],quaternion[:3],ref,cal)):
            np.testing.assert_array_equal(full[:3],short)

    def test_past_window_labels_and_exact_temporal_truth(self):
        times=np.array([0.,.033,.067,.10])
        bits=np.r_[np.ones(25),np.zeros(8),np.ones(15),np.zeros(19),np.zeros(33)].astype(bool)
        labels, fraction=study.reference_labels(times,bits,.001)
        np.testing.assert_array_equal(labels,[-1,1,-1,0])
        self.assertEqual(study.first_sustained_true(bits,20),19)
        self.assertEqual(study.first_sustained_true(bits,50),None)
        self.assertAlmostEqual(study.end_separation(bits,.1,.001),.052)
        self.assertAlmostEqual(fraction[2],15/34)

    def test_mirror_seeds_disjoint_and_even_pairs(self):
        groups=[set(v) for v in (*offline.SPLITS.values(),*first.SEEDS.values(),*second.SEEDS.values())]
        for spec in study.MIRRORS.values():
            groups.append(set(n for even,*_ in spec for n in (even,even+1)))
            self.assertTrue(all(even%2==0 for even,*_ in spec))
        self.assertEqual(sum(map(len,groups)),len(set.union(*groups)))

    def test_invalid_new_option_refuses_before_writing(self):
        with tempfile.TemporaryDirectory() as d:
            for invalid in ([.006,0.],[0.,5.],[np.nan,0.],[.004]):
                path=Path(d)/'empty'
                with self.assertRaises(ValueError):
                    tasks.run_case('T1',path,tool='plate',initial_lateral_and_yaw=invalid)
                self.assertFalse(path.exists())

    def test_heldout_without_pilot_refuses_before_session_creation(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'empty'
            with self.assertRaises(ValueError):
                study.collect('holdout',path,path,path,path)
            self.assertFalse(path.exists())


if __name__ == '__main__':
    unittest.main()
