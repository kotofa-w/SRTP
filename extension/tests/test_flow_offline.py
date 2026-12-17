"""Math and provenance checks for the optional offline flow prototype."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

try:
    import torch
except ImportError:
    torch = None

if torch is not None:
    from srtp_lekiwi import flow_offline as f


@unittest.skipIf(torch is None, "optional PyTorch CPU/GPU learning environment is not installed")
class FlowOfflineTest(unittest.TestCase):
    def test_linear_probability_path_and_derivative(self):
        z, a = torch.tensor([[3., 1.]]), torch.tensor([[-1., 4.]])
        t = torch.tensor([[.5]])
        x, velocity = f.path_target(z, a, t)
        torch.testing.assert_close(x, (z + a) / 2)
        for at, expected in ((0., z), (1., a)):
            value, _ = f.path_target(z, a, torch.full_like(t, at))
            torch.testing.assert_close(value, expected)
        x_next, _ = f.path_target(z, a, t + .01)
        torch.testing.assert_close((x_next - x) / .01, velocity, atol=1e-5, rtol=1e-5)

    def test_heun_integrates_condition_dependent_time(self):
        z = torch.zeros(3, 2)
        c = torch.arange(6).float().view(3, 2)
        y = f.heun(lambda x, condition, time: condition * 2 * time, z, c, 7)
        torch.testing.assert_close(y, c)
        with self.assertRaises(ValueError):
            f.heun(lambda x, c, t: x, z, c, 0)

    def test_heun_second_order_for_state_dependent_field(self):
        z = torch.ones(2, 2)
        c = torch.empty(2, 0)
        exact = z * np.e
        errors = [(f.heun(lambda x, c, t: x, z, c, steps) - exact).abs().max().item()
                  for steps in (8, 16, 32)]
        self.assertGreater(errors[0] / errors[1], 3.5)
        self.assertGreater(errors[1] / errors[2], 3.5)

    def test_windows_exclude_terminal_observation_and_reset_previous(self):
        q = np.zeros((7, 4)); q[:, 0] = 1
        s = np.zeros((7, 15))
        for offset in (100, 500):
            a = np.zeros((7, 9))
            a[:, 6] = np.arange(7) + offset
            obs, acts = f.windows(s, a, q, (0, 0), horizon=4)
            self.assertEqual(obs.shape, (3, len(f.FEATURES)))
            np.testing.assert_array_equal(acts[:, :, 0], np.arange(3)[:, None] + np.arange(4) + offset)
            self.assertEqual(obs[0, -3], 0)
            self.assertEqual(obs[1, -3], offset)
            self.assertNotIn(offset + 6, acts[:, :, 0])
        a[0, 6] = np.nan
        with self.assertRaises(ValueError):
            f.windows(s, a, q, (0, 0))

    def test_checkpoint_roundtrip_reproduces_predictions(self):
        torch.manual_seed(3)
        scale = (np.zeros(len(f.FEATURES), dtype=np.float32),
                 np.ones(len(f.FEATURES), dtype=np.float32),
                 np.zeros(3, dtype=np.float32), np.ones(3, dtype=np.float32))
        x = np.zeros((5, len(f.FEATURES)), dtype=np.float32)
        flow, bc = f.Model(True), f.Model(False)
        with tempfile.TemporaryDirectory() as tmp:
            model_path = Path(tmp) / "model.npz"
            f.save_models(model_path, flow, bc, scale)
            loaded_f, loaded_b, loaded_norm = f.load_models(model_path)
            before, after = f.predictions(flow, bc, scale, x), f.predictions(loaded_f, loaded_b, loaded_norm, x)
            for key in before:
                np.testing.assert_array_equal(before[key], after[key])

    def test_whole_episode_and_disturbance_seeds_are_disjoint(self):
        a, b, c = map(set, f.SPLITS.values())
        self.assertFalse(a & b or b & c or c & a)


if __name__ == "__main__":
    unittest.main()
