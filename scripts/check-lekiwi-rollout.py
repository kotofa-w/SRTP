"""Verify straight-push rollout against fixed scripted and full zero controls."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.pushing import PUSH_POSE, push_demo
from srtp_lekiwi.rollout import rollout


def main():
    with TemporaryDirectory(prefix='srtp-rollout-check-') as folder:
        root = Path(folder)
        legacy = push_demo(root / 'legacy')
        scripted = rollout(lambda _, frame: np.r_[PUSH_POSE, .04 if 9 <= frame < 219 else 0., 0., 0.],
                           root / 'scripted', source='scripted')
        zero = rollout(lambda *_: np.zeros(9), root / 'zero', source='zero')
        for result, passed in ((scripted, True), (zero, False)):
            assert result['frames'] == 234 and result['physics_steps'] == 7722
            assert result['planar']['planar_target_met'] is passed
            assert result['physics']['physical_push_verified'] is passed
            assert result['physics']['nonhand_robot_contact_steps'] == 0
            assert result['physics']['object_initial_xyz_m'] == legacy['object_initial_xyz']
        assert scripted['physics']['hand_contact_steps'] == legacy['hand_contact_steps'] > 0
        assert scripted['physics']['object_final_xyz_m'] == legacy['object_final_xyz']
        first = scripted['physics']['first_hand_contact_s']
        fraction = scripted['physics']['hand_contact_fraction_in_span']
        longest_gap = scripted['physics']['longest_hand_contact_gap_in_span_s']
        assert 0. < first < scripted['simulation_duration_s']
        assert 0. < fraction <= 1.
        assert longest_gap >= 0 and (longest_gap == 0.) == (fraction == 1.)
        assert zero['physics']['hand_contact_steps'] == 0
        for name in ('first_hand_contact_s', 'hand_contact_fraction_in_span', 'longest_hand_contact_gap_in_span_s'):
            assert zero['physics'][name] is None
        assert np.isclose(zero['planar']['forward_progress_m'], 0.)
        try:
            rollout(lambda *_: np.zeros(9), root / 'zero', source='zero')
        except FileExistsError:
            pass
        else:
            raise AssertionError('Existing rollout output directory was accepted')
        for mode in ('scripted', 'zero'):
            with np.load(root / mode / 'trajectory.npz', allow_pickle=False) as trajectory:
                assert trajectory['states'].shape == (234, 15)
                assert trajectory['actions'].shape == (234, 9)
                assert np.all(np.diff(trajectory['timestamps']) > 0)
                offline = json.loads((root / mode / 'evaluation.json').read_text())
                assert offline['physical_contact_verified'] is None
        print(json.dumps({'scripted': scripted, 'zero': zero}, allow_nan=False))


if __name__ == '__main__':
    main()
