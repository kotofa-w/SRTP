import tempfile
import unittest
from pathlib import Path

import numpy as np

from srtp_lekiwi import flow_closed_loop as loop
from srtp_lekiwi.flow_offline import windows
from srtp_lekiwi.push_tasks import run_case


class FlowClosedLoopTest(unittest.TestCase):
    def test_live_features_match_offline_and_previous_own_action(self):
        rng = np.random.default_rng(5)
        s = rng.normal(size=(12, 15))
        a = rng.normal(size=(12, 9))
        q = rng.normal(size=(12, 4))
        q /= np.linalg.norm(q, axis=1, keepdims=True)
        goal = rng.normal(size=2)
        features, _ = windows(s, a, q, goal)
        for k in range(len(features)):
            actual = loop.observation_features(s[k], q[k], goal, a[k-1, 6:] if k else np.zeros(3))
            np.testing.assert_array_equal(features[k], actual)

    def test_joint_velocity_and_slew_caps(self):
        prev = np.zeros(3)
        for raw in np.random.default_rng(1).normal(0, 1000, size=(1000, 3)):
            command = loop.bounded_command(raw, prev)
            np.testing.assert_array_less(np.abs(command-prev), loop.SLEW + 1e-12)
            self.assertLessEqual(np.linalg.norm(command[:2]), loop.PLANAR_LIMIT + 1e-12)
            self.assertLessEqual(abs(command[2]), loop.YAW_LIMIT + 1e-12)
            prev = command
        with self.assertRaises(ValueError):
            loop.bounded_command([np.nan, 0, 0], prev)

    def test_reject_bad_checkpoint_before_writing_any_output(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            (root / "manifest.json").write_text("{}")
            (root / "weights.npz").write_text("wrong")
            with self.assertRaises(ValueError):
                loop.evaluate(root, root / "weights.npz", "pilot", root / "results")
            self.assertFalse((root / "results").exists())

    def test_holdout_without_pilot_and_provenance_without_factory_are_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            output = root / "results"
            with self.assertRaises(ValueError):
                loop.evaluate(root, root / "weights.npz", "holdout", output)
            with self.assertRaises(ValueError):
                run_case("T1", output, controller_provenance=loop.make_provenance("pilot", "bc", 0))
            self.assertFalse(output.exists())

    def test_locked_seed_sets_disjoint(self):
        from srtp_lekiwi.flow_offline import SPLITS
        sets = [set(seeds) for seeds in (*SPLITS.values(), *loop.SEEDS.values())]
        self.assertEqual(sum(map(len, sets)), len(set.union(*sets)))
        self.assertEqual(loop.case_rng("T1", 140), loop.case_rng("T1", 140))
        self.assertNotEqual(loop.case_rng("T1", 140), loop.case_rng("T2", 140))
        self.assertNotEqual(loop.case_rng("T1", 140), loop.case_rng("T1", 150))


if __name__ == "__main__":
    unittest.main()
