import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from srtp_lekiwi import flow_terminal_stop as stop
from srtp_lekiwi import flow_closed_loop as base
from srtp_lekiwi import flow_offline as offline


class TerminalStopTest(unittest.TestCase):
    def test_two_ticks_lateral_gate_and_no_release(self):
        g = stop.StopGate([0., 0.], [.05, 0.])
        for p in ([.045, 0.], [.047, 0.], [.048, .02], [.047, 0.]):
            self.assertFalse(g.update(p)[0])
        self.assertTrue(g.update([.048, 0.])[0])
        self.assertTrue(g.update([.01, 0.])[0])

    def test_along_reference_not_axes(self):
        g = stop.StopGate([0., 0.], [0., .15])
        self.assertFalse(g.update([.02, .149])[0])
        self.assertFalse(g.update([.001, .148])[0])
        self.assertTrue(g.update([.001, .149])[0])

    def test_brakes_from_resolved_prior_without_calling_learner_or_reacquiring(self):
        class Fake:
            calls = 0
            def __call__(self, obs):
                self.calls += 1
                return np.r_[np.zeros(6), .057, -.01, 5.]
        ref, learner = SimpleNamespace(xy=np.array([[0., 0.], [.05, 0.]])), Fake()
        guard = stop.StopAssistedPush(ref, np.zeros(6), learner)
        s = np.zeros(15)
        s[9] = .047
        obs = SimpleNamespace(state=s, timestamp=0.)
        a = guard(obs)
        self.assertEqual(learner.calls, 1)
        s[9] = .048
        b = guard(obs)
        self.assertEqual(learner.calls, 1)
        np.testing.assert_allclose(b[6:], base.bounded_command(np.zeros(3), a[6:]))
        s[9] = 0.
        c = b
        for _ in range(30):
            prev = c.copy()
            c = guard(obs)
            np.testing.assert_array_less(np.abs(c[6:]-prev[6:]), base.SLEW + 1e-12)
        self.assertTrue(guard.stop_requested)
        np.testing.assert_array_equal(c[6:], np.zeros(3))
        self.assertEqual(learner.calls, 1)

    def test_heldout_refuses_if_pilot_missing_and_no_output_directory(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            with self.assertRaises(ValueError):
                stop.run_trial("holdout", root, root, root, root, root/"output")
            self.assertFalse((root/"output").exists())

    def test_phases_disjoint_from_earlier_runs_and_offline_inputs(self):
        sets = [set(seeds) for seeds in
                (*offline.SPLITS.values(), *base.SEEDS.values(), *stop.SEEDS.values())]
        self.assertEqual(sum(map(len, sets)), len(set.union(*sets)))


if __name__ == "__main__":
    unittest.main()
