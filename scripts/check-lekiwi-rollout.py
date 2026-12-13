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

        def policy(_, frame):
            return np.r_[PUSH_POSE, .04 if 9 <= frame < 219 else 0., 0., 0.]

        scripted = rollout(policy, root / 'scripted', source='scripted')
        assert 'hand_contact_window' not in scripted['physics']
        assert 'initial_object_y_offset_m' not in scripted
        ini = np.array(scripted['physics']['object_initial_xyz_m'])
        for label, shift in [('left', -.01), ('center', 0.), ('right', .01)]:
            offset_run = rollout(lambda *_: np.r_[PUSH_POSE, 0., 0., 0.],
                                 root / label, source='offset-smoke', duration=.1,
                                 initial_object_y_offset_m=shift)
            assert offset_run['initial_object_y_offset_m'] == shift
            assert not offset_run['physics']['initial_robot_contacts']
            np.testing.assert_allclose(offset_run['physics']['object_initial_xyz_m'],
                                       ini + [0., shift, 0.], rtol=0., atol=1e-7)
            with np.load(root / label / 'trajectory.npz', allow_pickle=False) as trajectory:
                np.testing.assert_allclose(trajectory['states'][0, 9:12],
                                           ini + [0., shift, 0.], rtol=0., atol=1e-7)
        try:
            rollout(policy, root / 'invalid', source='invalid', initial_object_y_offset_m=np.nan)
        except ValueError:
            assert not (root / 'invalid').exists()
        else:
            raise AssertionError('Nonfinite offset was accepted')
        measured = rollout(policy, root / 'measured', source='scripted', contact_window_steps=(1, 7722))
        assert measured['planar'] == scripted['planar']
        window = measured['physics']['hand_contact_window']
        assert measured['physics'] == {**scripted['physics'], 'hand_contact_window': window}
        assert window['contact_steps'] == scripted['physics']['hand_contact_steps']
        assert window['contact_fraction'] == window['contact_steps'] / 7722
        assert window['status'] == 'contact_at_end' and window['terminal_gap_steps'] == 0
        zero = rollout(lambda *_: np.zeros(9), root / 'zero', source='zero', contact_window_steps=(1, 7722))
        missed = zero['physics']['hand_contact_window']
        assert missed['status'] == 'no_contact' and missed['contact_fraction'] == 0
        assert missed['longest_gap_steps'] == missed['terminal_gap_steps'] == 7722
        for mode, expected in (('measured', window), ('zero', missed)):
            saved = json.loads((root / mode / 'rollout.json').read_text())
            assert saved['physics']['hand_contact_window'] == expected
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
        print(json.dumps({'scripted': scripted, 'scripted_window': window, 'zero': zero}, allow_nan=False))


if __name__ == '__main__':
    main()
