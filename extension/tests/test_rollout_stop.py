"""Regression checks for the goal-triggered stop in simulated push rollouts."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from srtp_lekiwi.pushing import PUSH_POSE
from srtp_lekiwi.rollout import (
    PushProgressFilter, align_push, assist_forward, estimate_jaw_y, rollout, rollout_checkpoint, stop_report,
)


class RolloutStopTests(unittest.TestCase):
    def test_filtered_stop_keeps_stable_signal_immediate(self):
        progress = PushProgressFilter()
        for _ in range(30):
            self.assertFalse(progress.update(.4, .05)[1])
        self.assertFalse(progress.active)
        self.assertTrue(progress.update(.451, .05)[1])
        with self.assertRaisesRegex(ValueError, 'stop unloading'):
            rollout(None, None, source='scripted', filtered_stop=True)

    def test_noisy_approach_and_consecutive_filtered_hits(self):
        progress = PushProgressFilter()
        for x in [.399, .401] * 15:
            self.assertFalse(progress.update(x, .05)[1])
        self.assertTrue(progress.active)
        self.assertAlmostEqual(progress.origin, .4)
        for x in [.449, .449, .453, .445]:
            self.assertFalse(progress.update(x, .05)[1])
        self.assertEqual(progress.hits, 0)
        for x in [.451, .451, .451]:
            self.assertFalse(progress.update(x, .05)[1])
        self.assertTrue(progress.update(.451, .05)[1])

    def test_unloading_latches_base_and_scores_unmodified_observations(self):
        with self.assertRaisesRegex(ValueError, 'estimated alignment'):
            rollout(None, None, source='scripted', unload_stop=True)

        def false_progress(state, frame):
            state[9] += .060 if frame else 0.
            return state

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'trial'
            report = rollout(lambda s, i: np.r_[PUSH_POSE, .05, 0., 0.],
                             dest, source='scripted', duration=1.5, auto_stop=True,
                             estimated_alignment=True, unload_stop=True,
                             control_observer=false_progress)
            self.assertEqual(report['auto_stop']['trigger_frame'], 1)
            self.assertFalse(report['auto_stop']['task_passed'])
            with np.load(dest / 'trajectory.npz') as data:
                actions = data['actions']
                self.assertFalse(actions[1:, 6:].any())
                self.assertLess(np.ptp(data['states'][:, 9]), .001)
                change = actions[:, [1, 3]] - actions[0, [1, 3]]
                np.testing.assert_allclose(change[1], [-.018, .05], atol=1e-5)
                np.testing.assert_allclose(change[-1], [-.45, 1.25], atol=1e-5)

    def test_fixed_reach_uses_base_pose_and_requires_stop(self):
        state = np.zeros(15)
        state[7] = .024
        state[10] = -.01
        for angle, expected in [(0, .024), (5, .05188984), (-5, -.00388984)]:
            state[8] = np.radians(angle)
            self.assertAlmostEqual(estimate_jaw_y(state), expected)
        with self.assertRaisesRegex(ValueError, 'only one'):
            rollout_checkpoint(None, None, estimated_alignment=True, forward_assist=True)
        with self.assertRaisesRegex(ValueError, 'only one'):
            rollout(None, None, source='scripted', estimated_alignment=True, alignment_assist=True)
        with self.assertRaisesRegex(ValueError, 'automatic stopping'):
            rollout(None, None, source='scripted', estimated_alignment=True)

    def test_alignment_uses_jaw_and_heading_before_accelerating(self):
        state = np.zeros(15)
        action = np.r_[PUSH_POSE, .052, .01, 0.]
        state[8] = np.radians(-3.)
        np.testing.assert_allclose(align_push(state, action, .02, .05)[6:], [.012, -.06, 12.])
        state[8] = 0.
        state[7] = -.025
        np.testing.assert_allclose(align_push(state, action, 0., .05)[6:], [.052, 0., 0.])
        np.testing.assert_allclose(align_push(state, action, -.001, .009)[6:], [.030, .004, 0.])
        with self.assertRaisesRegex(ValueError, 'only one'):
            rollout_checkpoint(None, None, alignment_assist=True, forward_assist=True)
        with self.assertRaisesRegex(ValueError, 'automatic stopping'):
            rollout(None, None, source='scripted', alignment_assist=True)

    def test_forward_assist_only_changes_aligned_slow_forward_command(self):
        state = np.zeros(15)
        action = np.r_[PUSH_POSE, .006, -.01, .1]
        for offset in (-.003, .003, .02):
            state[10] = offset
            np.testing.assert_array_equal(assist_forward(state, action), action)
        state[7], state[10] = .024, .026
        expected = action.copy()
        expected[6] = .044
        np.testing.assert_array_equal(assist_forward(state, action), expected)
        self.assertEqual(action[6], .006)
        action[6] = .052
        self.assertEqual(assist_forward(state, action)[6], .052)
        with self.assertRaisesRegex(ValueError, 'automatic stopping'):
            rollout_checkpoint(None, None, forward_assist=True, auto_stop=False)

    def test_stop_latches_and_skips_policy(self):
        calls = []

        def forward(state, frame):
            calls.append(frame)
            return np.r_[PUSH_POSE, .05, 0., 0.]

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'rollout'
            result = rollout(forward, dest, source='scripted', auto_stop=True)
            stop = result['auto_stop']
            self.assertTrue(stop['task_passed'])
            trigger = stop['trigger_frame']
            self.assertEqual(calls, list(range(trigger)))
            with np.load(dest / 'trajectory.npz') as data:
                self.assertFalse(data['actions'][trigger:, 6:].any())
                progress = data['states'][:, 9] - data['states'][0, 9]
                self.assertEqual(np.flatnonzero(progress >= .05)[0], trigger)

    def test_no_false_success(self):
        def obs(x):
            state = np.zeros(15)
            state[9] = x
            return {'state': state, 'timestamp': 0.}

        rows = [(obs(0.), None)] + [(obs(.052), None) for _ in range(10)]
        self.assertTrue(stop_report(rows, obs(.052), 1, .05)['stopped_on_target'])
        self.assertFalse(stop_report(rows, obs(.052), None, .05)['settled'])
        self.assertFalse(stop_report(rows, obs(.052), 2, .05)['settled'])
        self.assertFalse(stop_report(rows, obs(.053), 1, .05)['settled'])
        for x in (.049, .056):
            plateau = rows[:1] + [(obs(x), None) for _ in range(10)]
            self.assertFalse(stop_report(plateau, obs(x), 1, .05)['stopped_on_target'])


if __name__ == '__main__':
    unittest.main()
