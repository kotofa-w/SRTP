"""BC preprocessing must agree between training and a single live state."""
import unittest

import torch

from srtp_lekiwi.learning import FEATURES, normalize_state, state_features


class LearningFeaturesTests(unittest.TestCase):
    def test_relative_xy_in_base_frame(self):
        x = torch.zeros(2, 15)
        x[:, 6:8] = torch.tensor([1., 2.])
        x[:, 9:11] = torch.tensor([1.4, 2.1])
        x[1, 8] = torch.pi / 2
        original = x.clone()
        features = state_features(x, FEATURES)
        torch.testing.assert_close(features[:, 9:11], torch.tensor([[.4, .1], [.1, -.4]]))
        torch.testing.assert_close(x, original)
        torch.testing.assert_close(features[1], state_features(x[1], FEATURES))

    def test_legacy_checkpoints_keep_unclipped_world_coordinates(self):
        ck = dict(state_mean=torch.zeros(15), state_std=torch.ones(15))
        x = torch.zeros(15)
        x[6], x[9] = 1., 8.
        torch.testing.assert_close(normalize_state(x, ck), x)
        self.assertEqual(normalize_state(x, dict(ck, features=FEATURES))[9].item(), 5.)
        with self.assertRaises(ValueError):
            normalize_state(x, dict(ck, features="unknown"))


if __name__ == "__main__":
    unittest.main()
