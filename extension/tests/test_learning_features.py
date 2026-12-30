"""BC preprocessing must agree between training and a single live state."""
import unittest
import tempfile
from pathlib import Path

import numpy as np
import torch

from srtp_lekiwi.learning import FEATURES, normalize_state, state_features
from srtp_lekiwi.review_batch import grouped_validation, iter_episode_rows, reviewed_records, supervision_mask


class LearningFeaturesTests(unittest.TestCase):
    def test_runner_and_recorder_stops_are_not_action_labels(self):
        records = [dict(frame_start=0, frame_stop=3, original_metadata=dict(metadata=dict(
            input='desktop-keyboard', termination='stop_recording', final_base_velocity=[0]*3))),
            dict(frame_start=3, frame_stop=33, original_metadata=dict(metadata=dict(
                protocol='continuous-push-t1-t6-v1', settle_frames=27)))]
        arrays = dict(states=np.zeros((33, 15)), actions=np.zeros((33, 9)))
        # Identical zero values can be genuine commands on either side of a boundary.
        np.testing.assert_array_equal(np.flatnonzero(supervision_mask(arrays, records, {})), [0, 1, 3, 4])
        records[1]['frame_stop'] = 31
        with self.assertRaisesRegex(ValueError, 'No supervised'):
            supervision_mask(arrays, records, {})

    def test_connected_starts_and_mirrors_stay_together(self):
        data = dict(episode_index=np.arange(5), states=np.array([[0], [0], [1], [2], [3]]))
        meta = [{}, dict(recording_start_id='a'), dict(recording_start_id='a', offset_mm=4),
                dict(offset_mm=-4), dict(offset_mm=6)]
        records = [dict(original_metadata=dict(metadata=m)) for m in meta]
        for seed in range(5):
            _, held, groups = grouped_validation(data, records, np.random.default_rng(seed))
            self.assertEqual(len(set(groups)), 2)
            self.assertIn(set(held), ({0, 1, 2, 3}, {4}))

    def test_sparse_readback_checks_actual_frame(self):
        ids = np.repeat(np.arange(3), 2)
        rows = [dict(index=i, episode_index=e, frame_index=i % 2) for i, e in enumerate(ids)]
        self.assertEqual([i for i, _ in iter_episode_rows(rows, ids, [0, 2])], [0, 1, 4, 5])
        rows[4] = rows[2]
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            list(iter_episode_rows(rows, ids, [0, 2]))

    def test_anonymous_multi_episode_is_not_a_reviewed_batch(self):
        with tempfile.TemporaryDirectory() as root, self.assertRaisesRegex(ValueError, 'reviewed source'):
            reviewed_records(Path(root)/'mix.npz', {}, dict(episode_index=[0, 1]), {})

    def test_reexports_and_family_zero_are_connected(self):
        data = dict(episode_index=np.arange(3), states=np.arange(3)[:, None])
        meta = [dict(physical_initial_family_id=0),
                dict(physical_initial_family_id=0, source_operation_id='s'),
                dict(source_operation_id='s')]
        records = [dict(original_metadata=dict(metadata=m)) for m in meta]
        _, held, groups = grouped_validation(data, records, np.random.default_rng(0))
        self.assertEqual(len(set(groups)), 1)
        self.assertEqual(len(held), 0)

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
