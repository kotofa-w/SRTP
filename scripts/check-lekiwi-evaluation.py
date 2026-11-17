"""Run with the existing WSL Python; no simulation or GPU required."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.evaluation import evaluate


def main():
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
            'invalid-time', 'nonfinite', 'invalid-shape', 'interleaved-episodes']}))


if __name__ == '__main__':
    main()
