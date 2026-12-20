import unittest
from types import SimpleNamespace

import numpy as np
import torch

from srtp_lekiwi import reapproach_assay as assay


class ShadowLearner:
    def __init__(self):
        self.previous = np.zeros(3)
        self.rng = torch.Generator().manual_seed(7)

    def __call__(self, obs):
        torch.rand(1, generator=self.rng)
        target = assay.loop.bounded_command([.04, -.015, 10.], self.previous)
        observation_fields = vars(obs)
        assert set(observation_fields) == {"timestamp", "state", "object_quat"}
        self.previous = target
        return np.r_[np.zeros(6), target]


class ReapproachTest(unittest.TestCase):
    def test_schedule_exact_boundaries(self):
        for setup in assay.SETUPS:
            for arm in assay.ARMS:
                self.assertEqual(assay.request(65, setup, arm), .095)
                self.assertEqual(assay.request(66, setup, arm), .008)
                self.assertEqual(assay.request(81, setup, arm), -.035 if setup == "separated" else .008)
                self.assertEqual(assay.request(113, setup, arm), 0. if setup == "separated" else .008)
                self.assertEqual(assay.request(114, setup, arm), { "sham": 0., "probe": .055, "continue": None}[arm])
                self.assertEqual(assay.request(149, setup, arm), assay.request(114, setup, arm))
                self.assertIsNone(assay.request(150, setup, arm))

    def test_no_truth_access_and_replay_continuity(self):
        class Observation:
            timestamp, state, object_quat = 0., np.zeros(15), np.array([1., 0., 0., 0.])
            @property
            def tcp_pose(self):
                raise AssertionError("No true TCP allowed")
            @property
            def tool_contact(self):
                raise AssertionError("No solver contact allowed")
        a = assay.ScheduledAssay(ShadowLearner(), "slow", "continue")
        b = assay.ScheduledAssay(ShadowLearner(), "slow", "probe")
        for n in range(156):
            x, y = a(Observation()), b(Observation())
            if n < assay.START:
                np.testing.assert_array_equal(x, y)
            np.testing.assert_array_equal(b.learner.previous, b.applied[n])
            if n > 0:
                self.assertTrue((np.abs(b.applied[n]-b.applied[n-1]) <= assay.loop.SLEW+1e-14).all())
        self.assertEqual(a.clock_rng, b.clock_rng)
        self.assertNotEqual(a.applied[assay.START][0], b.applied[assay.START][0])

    def test_contact_qualification_and_no_future_confirmation(self):
        t = np.rint(np.arange(210)/30*1000)/1000
        d = {"timestamps": t, "states": np.zeros((len(t),15)), "reference_xy": np.array([[0.,0.],[.05,0.]]),
             "tool_contact": np.zeros(7000, dtype=bool), "non_tool_contact": np.zeros(7000, dtype=bool)}
        d["tool_contact"][2500:2600] = True
        d["tool_contact"][4951:5151] = True
        report = assay.window_metrics(d)
        self.assertEqual(report["offline_setup"], "separated")
        self.assertFalse(report["window_confirmed_touch"])
        d["tool_contact"][4950] = True
        self.assertEqual(assay.window_metrics(d)["window_first_50ms_touch_confirmation_ms"], 1200)
        d["tool_contact"][3600:3800] = True
        self.assertEqual(assay.window_metrics(d)["offline_setup"], "slow")

    def test_no_signal_if_few_benefits_or_any_harm(self):
        r = {"setup": "separated", "qualified": 4, "exclusive_window_touch": 2,
             "comparisons": {"continue": {"losses": 0, "new_foreign_contact": 0, "new_slow_persistent_gap": 0}}}
        self.assertFalse(assay.aggregate_gate([r])["supports_further_fixed_window_study"])
        r["exclusive_window_touch"] = 3
        self.assertTrue(assay.aggregate_gate([r])["supports_further_fixed_window_study"])
        r["comparisons"]["continue"]["losses"] = 1
        self.assertFalse(assay.aggregate_gate([r])["supports_further_fixed_window_study"])
