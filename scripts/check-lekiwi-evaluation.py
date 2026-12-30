"""Run with the existing WSL Python; no simulation or GPU required."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

from lekiwi_input_coverage import coverage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.evaluation import HandContactWindow, evaluate


def check_hand_contact_window():
    def measure(samples, start=1, end=10):
        window = HandContactWindow(start, end)
        for sample in samples:
            window.observe(sample)
        return window.report()

    checks = []
    for name, samples, status, contacts, longest, tail in (
        ('continuous', [True] * 10, 'contact_at_end', 10, 0, 0),
        ('early-drop', [True] * 3 + [False] * 7, 'terminal_loss', 3, 7, 7),
        ('never-touched', [False] * 10, 'no_contact', 0, 10, 10),
        ('late-recontact', [False] * 2 + [True] + [False] * 6 + [True], 'contact_at_end', 2, 6, 0),
        ('approach', [False] * 9 + [True], 'contact_at_end', 1, 9, 0),
    ):
        report = measure(samples)
        assert report['status'] == status and report['contact_steps'] == contacts
        assert report['contact_fraction'] == contacts / 10
        assert (report['longest_gap_steps'], report['terminal_gap_steps']) == (longest, tail)
        checks.append(name)
    # Same contact fraction, longest gap and endpoints; only the number of losses differs.
    pair = [measure([bit == '1' for bit in bits]) for bits in ('1100110011', '1100101011')]
    assert [report['contact_loss_count'] for report in pair] == [2, 3]
    assert {**pair[0], 'contact_loss_count': 3} == pair[1]
    assert measure([True] * 3 + [False] * 7)['contact_loss_count'] == 1
    assert measure([False] * 10)['contact_loss_count'] == 0
    checks.append('contact-loss-count')
    clipped = measure([True, False, True, False, True], 2, 4)
    assert clipped['status'] == 'terminal_loss' and clipped['contact_fraction'] == 1 / 3
    assert clipped['contact_loss_count'] == 1  # Ignore 1→2; count 3→4.
    assert measure([False, True, False], 2, 2)['contact_loss_count'] == 0
    assert measure([False, True, False], 2, 2)['contact_fraction'] == 1.
    checks.append('inclusive-bounds')
    for samples, count, reason in (([], 0, 'not_reached'), ([True] * 9, 9, 'truncated'),
                                   ([True] * 9 + [None], 9, 'missing_sample')):
        report = measure(samples)
        assert report['observed_steps'] == count and report['status'] == 'unavailable'
        assert report['unavailable_reason'] == reason
        for key in ('contact_steps', 'contact_fraction', 'longest_gap_steps', 'terminal_gap_steps',
                    'contact_loss_count'):
            assert report[key] is None
    checks.append('incomplete-or-missing')
    for bounds in ((0, 2), (2, 1), (1, 1.5), (True, 1)):
        try:
            HandContactWindow(*bounds)
        except ValueError:
            pass
        else:
            raise AssertionError(f'Invalid contact window accepted: {bounds}')
    try:
        measure([np.nan])
    except ValueError:
        pass
    else:
        raise AssertionError('NaN must not be counted as contact')
    return checks + ['invalid-bounds', 'invalid-observation']


def check_input_coverage(root):
    # Synthetic only: two identical Y starts, 0.05 mm per-frame std, held-out Y = 10 mm.
    path = root / 'coverage.npz'
    states = np.zeros((702, 15))
    states[:234, 10] = .01
    states[234:, 10] = np.tile([0., .0001], 234)
    np.savez(path, states=states, actions=np.zeros((702, 9)),
             episode_index=np.repeat([2, 0, 1], 234), timestamps=np.tile(np.arange(234), 3))
    report = coverage(path, seed=3)
    assert report['train_episodes'] == [0, 1] and report['validation_episodes'] == [2]
    assert report['train_frames'] == 468 and report['validation_frames'] == 234
    y = report['train_object_y']
    assert y['initial_range_mm'] == [0., 0.] and y['distinct_initial_values'] == 1
    assert not y['scale_floor_used'] and np.isclose(y['frame_std_mm'], .05)
    np.testing.assert_allclose([row['normalized_delta'] for row in y['offsets']], [-200., 0., 200.])
    changed = coverage(path, seed=0)
    assert changed['validation_episodes'] == [0, 1] and changed['train_episodes'] == [2]
    assert not changed['reviewed_sources_verified']
    np.savez(path, states=states[:2], actions=np.zeros((2, 9)), episode_index=[7, 7], timestamps=[0., 1.])
    single = coverage(path, y_offsets_mm=[1.])
    y = single['train_object_y']
    assert not single['validation_episodes'] and y['frame_std_mm'] == 0. and y['scale_floor_used']
    assert y['offsets'][0]['normalized_delta'] == 1000.


def main():
    window_checks = check_hand_contact_window()
    with TemporaryDirectory() as folder:
        root = Path(folder)
        check_input_coverage(root)
        states = np.zeros((9, 15))
        # Straight, lateral departure, and backward-then-forward motion.
        states[:, 9:11] = [[0, 0], [.03, 0], [.06, 0],
                           [0, 0], [.03, .03], [.06, 0],
                           [0, 0], [-.01, 0], [.06, 0]]
        arrays = dict(states=states, actions=np.zeros((9, 9)),
                      timestamps=np.tile([0., .5, 1.], 3),
                      episode_index=np.repeat([0, 1, 2], 3))
        dataset = root / 'demo.npz'
        np.savez(dataset, **arrays)
        report = evaluate(dataset, root / 'report.json')
        first, lateral, backward = report['episodes']
        assert first['planar_target_met'] and first['straightness_ratio'] == 1
        assert not lateral['planar_target_met']
        assert np.isclose(backward['sampled_backward_travel_m'], .01)
        assert report['physical_contact_verified'] is None
        try:
            evaluate(dataset, root / 'report.json')
        except FileExistsError:
            pass
        else:
            raise AssertionError('Existing output was overwritten')
        for name, changes in (
            ('time', {'timestamps': np.zeros(9)}),
            ('finite', {'states': np.full((9, 15), np.nan)}),
            ('shape', {'actions': np.zeros((8, 9))}),
            ('episodes', {'episode_index': np.tile([0, 1, 2], 3)}),
        ):
            np.savez(dataset, **{**arrays, **changes})
            try:
                evaluate(dataset, root / f'{name}.json')
            except ValueError:
                pass
            else:
                raise AssertionError(f'Invalid {name} accepted')
        print(json.dumps({'passed': True, 'checks': [
            'straight', 'lateral', 'backward', 'no-overwrite',
            'invalid-time', 'nonfinite', 'invalid-shape', 'interleaved-episodes'],
            'window_checks': window_checks,
            'coverage_checks': ['train-only-scaling', 'initial-vs-frame', 'seed-change', 'single-episode-floor']}))


if __name__ == '__main__':
    main()
