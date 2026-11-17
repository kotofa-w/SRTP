"""Check shared push initialization and recording without claiming human input."""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))

import numpy as np

from srtp_lekiwi.data import append_final_frame, check_trajectory_path, save_trajectory
from srtp_lekiwi.evaluation import evaluate
from srtp_lekiwi.pushing import PUSH_POSE, prepare_push_scene, push_demo
from srtp_lekiwi.simulation import Simulation
from srtp_lekiwi.teleoperation import KeyboardController


def check():
    with tempfile.TemporaryDirectory(prefix='srtp-trial-') as directory:
        root = Path(directory)
        sim = Simulation(root / 'manual')
        assert prepare_push_scene(sim) == []
        initial = sim.get_observation()
        other = Simulation(root / 'scripted-initial')
        prepare_push_scene(other)
        np.testing.assert_array_equal(initial['state'], other.get_observation()['state'])
        controller = KeyboardController(initial_arm=sim.action[:6])
        np.testing.assert_allclose(controller.get_action()[:6], PUSH_POSE)
        np.testing.assert_array_equal(controller.get_action()[6:], [0., 0., 0.])
        with patch('srtp_lekiwi.teleoperation.time.monotonic', return_value=10.):
            controller.on_key(ord('W'))
            action = controller.get_action()
            assert action[6] > 0
            controller.on_key(ord('G'))
            assert controller.get_action()[0] > PUSH_POSE[0]
        with patch('srtp_lekiwi.teleoperation.time.monotonic', return_value=10.3):
            np.testing.assert_array_equal(controller.get_action()[6:], [0., 0., 0.])
        controller.on_key(ord('W'))
        controller.on_key(ord(' '))
        np.testing.assert_array_equal(controller.get_action()[6:], [0., 0., 0.])
        controller.on_key(ord('Q'))
        assert controller.stopped

        rows = []
        for _ in range(5):
            action = sim.send_action(np.r_[PUSH_POSE, .04, 0., 0.])
            rows.append((sim.get_observation(), action))
            sim.step()
        stopped = sim.send_action(np.r_[PUSH_POSE, 0., 0., 0.])
        append_final_frame(rows, sim.get_observation(), stopped)
        append_final_frame(rows, sim.get_observation(), stopped)
        assert len(rows) == 6  # Interrupt between observation and step: replace, do not duplicate.
        destination = root / 'probe.npz'
        save_trajectory(destination, rows, source='automated-interface-check',
                        metadata={'scene': 'push', 'operator_verified': False})
        report = evaluate(destination, root / 'evaluation.json')
        assert report['source'] == 'automated-interface-check'
        assert report['frames'] == 6
        with np.load(destination, allow_pickle=False) as data:
            assert data['states'].shape == (6, 15)
            assert np.all(np.diff(data['timestamps']) > 0)
            np.testing.assert_array_equal(data['actions'][-1, 6:], [0., 0., 0.])
        before = destination.read_bytes()
        try:
            save_trajectory(destination, rows, source='overwrite')
        except FileExistsError:
            pass
        else:
            raise AssertionError('Existing trajectory was overwritten')
        assert destination.read_bytes() == before
        sidecar_only = root / 'sidecar-only.npz'
        sidecar_only.with_suffix('.json').write_text('preserve')
        try:
            check_trajectory_path(sidecar_only)
        except FileExistsError:
            pass
        else:
            raise AssertionError('Existing sidecar was accepted')
        try:
            check_trajectory_path(root / 'no-suffix')
        except ValueError:
            pass
        else:
            raise AssertionError('Missing NPZ suffix was accepted')

        push = push_demo(root / 'push-regression')
        np.testing.assert_allclose(push['horizontal_displacement_m'], .06553654692885516,
                                   rtol=1e-6, atol=1e-8)
        return {'passed': True, 'scope': 'Automated checks only; no human demonstration.',
                'shared_initial_state_equal': True, 'arm_target_synchronized': True,
                'key_expiry_and_space_stop': True, 'recording_readback': True,
                'overwrite_prevention': True, 'frames_in_interface_check': 6,
                'interrupted_frame_timestamp_unique': True,
                'scripted_push_regression': push}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.output and args.output.exists():
        raise FileExistsError(args.output)
    result = check()
    payload = json.dumps(result, indent=2, allow_nan=False) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding='utf-8')
    print(payload)
