import unittest
from dataclasses import replace
import numpy as np

from srtp_lekiwi.full_bc_windows_prep import WindowBatch
from srtp_lekiwi.full_bc_station_selection import select_station_windows


class Selection(unittest.TestCase):
    def setUp(self):
        z, h = 215, 70
        f = np.arange(h,z+1)
        self.batch = WindowBatch(np.zeros((len(f), 16)),np.zeros((len(f),4,3)),
                                 f[:,None]+np.arange(4)<=z,f,z,z+1)
        self.states = np.zeros((z+1,15))
        self.states[:,9] = np.arange(z+1)*.0005+.0000001
        self.states[70:,9] = .03500001 + np.arange(z+1-70)*.00075
        self.ref = np.array([[0.,0.],[.15,0.]])

    def test_budget(self):
        b = select_station_windows(self.batch,self.states,self.ref)
        self.assertEqual(len(b.frames),15)
        self.assertEqual(int(b.valid_horizon_mask.sum()),54)
        np.testing.assert_array_equal(b.frames[-3:],[213,214,215])
        self.assertTrue(np.all(np.diff(b.frames[:12])>=4))
        self.assertEqual(int(b.frames[0]),70)

    def test_no_backfill(self):
        with self.assertRaisesRegex(ValueError,"station"):
            select_station_windows(self.batch,self.states*.90,self.ref)
        fast = self.states.copy()
        fast[71:,9] += .05
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            select_station_windows(self.batch,fast,self.ref)

    def test_reject_wrong_boundary_mask(self):
        fake = replace(self.batch,valid_horizon_mask=np.ones_like(self.batch.valid_horizon_mask))
        with self.assertRaisesRegex(ValueError,"Terminal masks"):
            select_station_windows(fake,self.states,self.ref)

    def test_select_first_crossing_after_dip(self):
        earlier = self.states.copy()
        earlier[75,9] = .043
        b=select_station_windows(self.batch,earlier,self.ref)
        self.assertEqual(int(b.frames[1]),75)


if __name__ == "__main__":
    unittest.main()
