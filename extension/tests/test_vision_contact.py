import unittest

import numpy as np

from srtp_lekiwi.vision_benchmark import Pose
from srtp_lekiwi.vision_contact import (GAP_GRID_MM, PILOT_SEEDS, TEST_SEEDS, classify, confusion,
                                        event_counts, fit_threshold, planar_gap_mm, views)


def row(i, contact, gap, mask=False):
    return dict(frame=6*i, sim_time_s=i * .2, truth_force_contact=contact, gap_mm=gap, mask=mask)


class VisionContactTests(unittest.TestCase):
    def test_distance_face_contact_and_overlap(self):
        tcp = np.eye(4)
        tcp[0, 3] = .04
        self.assertAlmostEqual(planar_gap_mm(Pose(0, 0, 0), tcp, .05), 0)
        tcp[0, 3] = .04 + .003
        self.assertAlmostEqual(planar_gap_mm(Pose(0, 0, 0), tcp, .05), 3.)
        tcp[0, 3] = .015
        self.assertEqual(planar_gap_mm(Pose(0, 0, 0), tcp, .05), 0.)

    def test_nearest_corner_and_rotation_invariance(self):
        tcp = np.eye(4)
        tcp[:2, 3] = .044, .060
        expected = np.hypot(.004, .010) * 1000
        self.assertAlmostEqual(planar_gap_mm(Pose(0, 0, 0), tcp, .020), expected)
        rotation = np.array([[0., -1.], [1., 0.]])
        tcp[:2, :2] = rotation @ tcp[:2, :2]
        tcp[:2, 3] = rotation @ tcp[:2, 3] + [2, 3]
        self.assertAlmostEqual(planar_gap_mm(Pose(2, 3, np.pi / 2), tcp, .020), expected)

    def test_invalid_inputs_and_unknown(self):
        self.assertIsNone(planar_gap_mm(None, np.eye(4), .05))
        self.assertIsNone(classify(None, 2.))
        with self.assertRaises(ValueError):
            planar_gap_mm(Pose(0, 0, 0), np.eye(3), .05)
        with self.assertRaises(ValueError):
            planar_gap_mm(Pose(np.nan, 0, 0), np.eye(4), .05)

    def test_unknown_not_an_absence(self):
        data = [row(0, True, 1.), row(1, True, None), row(2, False, None),
                row(3, False, 7.), row(4, True, 5.), row(5, False, 1.)]
        report = confusion(data, 2.)
        self.assertEqual([report[key] for key in ('tp', 'tn', 'fp', 'fn')], [1, 1, 1, 1])
        self.assertEqual((report['unknown_contact'], report['unknown_separation']), (1, 1))
        self.assertEqual(report['accuracy_valid'], .5)
        self.assertEqual(report['accuracy_unknown_not_correct'], 1 / 3)
        self.assertIsNone(confusion([row(0, True, None)], 2.)['accuracy_valid'])

    def test_threshold_fit_and_pilot_test_disjointness(self):
        self.assertFalse(set(PILOT_SEEDS) & set(TEST_SEEDS))
        data = [row(0, True, 1.7), row(1, False, 7.), row(2, False, None)]
        threshold, trials = fit_threshold(data)
        self.assertEqual(threshold, 2)
        self.assertEqual(len(trials), len(GAP_GRID_MM))
        with self.assertRaises(ValueError):
            fit_threshold(data[:1])

    def test_events_with_missing_are_unobservable(self):
        data = [row(0, True, 0.), row(1, True, None), row(2, False, 7.),
                row(3, True, 1.), row(4, False, 6.)]
        events = event_counts(data, 2.)
        self.assertEqual(events['loss']['truth_with_missing_boundary'], 1)
        self.assertEqual(events['loss']['observable_truth'], 1)
        self.assertEqual(events['loss']['matched'], 1)
        self.assertEqual(events['recontact']['matched'], 1)
        with self.assertRaises(ValueError):
            event_counts([data[0], data[2]], 2.)

    def test_stress_replaces_matching_frame_only(self):
        data = [row(0, True, 1.), row(0, True, None, True), row(1, False, 7.)]
        clean, stress, paired, masked = views(data)
        self.assertEqual([r['gap_mm'] for r in clean], [1., 7.])
        self.assertEqual([r['gap_mm'] for r in stress], [None, 7.])
        self.assertEqual([r['frame'] for r in paired], [r['frame'] for r in masked])


if __name__ == '__main__':
    unittest.main()
