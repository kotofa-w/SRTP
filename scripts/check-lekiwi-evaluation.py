"""Run with the existing WSL Python; no simulation or GPU required."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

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
    clipped = measure([True, False, True, False, True], 2, 4)
    assert clipped['status'] == 'terminal_loss' and clipped['contact_fraction'] == 1 / 3
    assert measure([False, True, False], 2, 2)['contact_fraction'] == 1.
    checks.append('inclusive-bounds')
    for samples, count, reason in (([], 0, 'not_reached'), ([True] * 9, 9, 'truncated'),
                                   ([True] * 9 + [None], 9, 'missing_sample')):
        report = measure(samples)
        assert report['observed_steps'] == count and report['status'] == 'unavailable'
        assert report['unavailable_reason'] == reason
        for key in ('contact_steps', 'contact_fraction', 'longest_gap_steps', 'terminal_gap_steps'):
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


def main():
    window_checks = check_hand_contact_window()
    with TemporaryDirectory() as folder:
        root = Path(folder)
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
            'window_checks': window_checks}))


if __name__ == '__main__':
    main()
