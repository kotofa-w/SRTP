import unittest

import numpy as np

from srtp_lekiwi import contact_observation as o


class ObservationTest(unittest.TestCase):
    def test_future_and_unsent_actions_do_not_enter_features(self):
        t = np.rint(np.arange(220)/30*1000)/1000
        s = np.zeros((len(t), 15))
        s[:,6], s[:,9] = t * .02,t * .010
        q = np.tile([1.,0.,0.,0.],(len(t),1))
        a = np.tile([0.]*6+[.020,0.,0.],(len(t),1))
        reference = np.array([[0.,0.],[.05,0.]])
        gold=o.features(t,s,q,a,reference)
        k=120
        a[k:,6] = -.090
        s[k+1:,9] += 5.
        poison=o.features(t,s,q,a,reference)
        self.assertTrue(gold["eligible"][k])
        for key in gold:
            np.testing.assert_array_equal(gold[key][:k+1],poison[key][:k+1])

    def test_events_confirm_only_after_third_tick_and_match_at_most_once(self):
        t = np.arange(8)/30
        s = np.array([1,1,1,0,1,1,2,2])
        self.assertEqual(o.events(s,t,1),[67])
        self.assertEqual(o.match([0,500],[30,60,700]),([30],[1,2]))

    def test_clock_only_preparation_and_early_branch(self):
        class Poison:
            def __getattribute__(self,name):
                raise AssertionError("No controller observation needed")
        a = o.ClockOnlyPreparation(np.zeros(6),"slow",20)
        b = o.ClockOnlyPreparation(np.zeros(6),"separated",20)
        for i in range(220):
            ax,bx = a(Poison()),b(Poison())
            if i<81 or i>200:
                np.testing.assert_array_equal(ax,bx)
        self.assertEqual(o.clock_target(114,"separated",28),.028)
        self.assertEqual(o.clock_target(114,"slow",28),.028)

    def test_fit_has_fixed_candidate_and_abstains_when_uncertain(self):
        d={"features":np.r_[np.zeros((10,len(o.FEATURES))),np.ones((10,len(o.FEATURES)))],
           "truth":np.r_[np.ones(10,dtype=int),np.full(10,2)]}
        one,two=o.train([d]),o.train([d])
        self.assertEqual(one,two)
        self.assertEqual(one["eligible_training_frames_slow_loss"],[10,10])
        self.assertIsNone(o.train([{"features":d["features"][:10],"truth":d["truth"][:10]}]))
