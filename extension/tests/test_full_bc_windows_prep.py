import unittest
import numpy as np
from srtp_lekiwi.full_bc_windows_prep import build_teacher_windows, check_split_groups

def setup():
    r, limit = 27, 50
    times = np.rint(np.arange(r+28)*1000/30)/1000
    s, a, q = np.zeros((len(times),15)),np.zeros((len(times),9)),np.zeros((len(times),4))
    s[:, 6] = np.arange(len(times))*1.e-3
    a[:r-1, 6] = .025
    q[:, 0] = 1
    args = s,a,q,times,[.15,0.]
    kw = dict(handoff_frame=14, released_frame=r, max_active_frames=limit,
              active_request_frame=r-1, episode_passed=True, foreign_contact_steps=0,
              physics_timestep_s=.001)
    return args,kw

class ContractTests(unittest.TestCase):
    def test_stop_horizon_mask(self):
        args,kw=setup()
        x=build_teacher_windows(*args,**kw)
        self.assertEqual(x.frames[[0,-1]].tolist(),[14,26])
        self.assertEqual(x.valid_horizon_mask[-4:].astype(int).tolist(),
                         [[1,1,1,1],[1,1,1,0],[1,1,0,0],[1,0,0,0]])
        self.assertEqual(x.applied_target_chunks[-1,0].tolist(),[0,0,0])
        self.assertAlmostEqual(float(x.observations[-1,-3]),.025)
        self.assertEqual(x.runner_settle_start,27)

    def test_admit_only_real_policy_zero(self):
        args,kw=setup()
        for wrong in (dict(active_request_frame=27),dict(released_frame=None),
                      dict(max_active_frames=31),dict(episode_passed=False),
                      dict(foreign_contact_steps=1)):
            with self.subTest(wrong=wrong),self.assertRaises(ValueError):
                build_teacher_windows(*args,**(kw|wrong))
        args[1][26,6]=.003   # runner can still show a long zero tail
        with self.assertRaises(ValueError):
            build_teacher_windows(*args,**kw)

    def test_settle_exact_intervals(self):
        args,kw=setup()
        bad_t=args[3].copy()
        bad_t[-1]+=.005
        with self.assertRaises(ValueError):
            build_teacher_windows(args[0],args[1],args[2],bad_t,args[4],**kw)

    def test_group_split_and_legacy_block(self):
        rows = [dict(split=split, physical_group_id=gid, initial_qpos_qvel_sha256=digest)
                for split,gid,digest in (("training","A","a1"),("training","A","a2"),
                                         ("development","B","b1"),("evaluation","C","c1"))]
        self.assertEqual(check_split_groups(rows), {"A":"training","B":"development","C":"evaluation"})
        for bad in (dict(rows[-1],physical_group_id="A"),dict(rows[-1],initial_qpos_qvel_sha256="a1")):
            with self.assertRaises(ValueError):
                check_split_groups(rows[:-1]+[bad])
        with self.assertRaises(ValueError):
            check_split_groups(rows,blocked_initial_digests=["c1"])

if __name__=='__main__':
    unittest.main()
