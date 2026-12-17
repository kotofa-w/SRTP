"""Offline, calibrated image+TCP planar contact-proxy study, not a controller."""

from argparse import ArgumentParser
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import cv2
import mujoco
import numpy as np

from .push_tasks import ScriptedPush, run_case
from .vision_benchmark import CUBE_M, CAMERA, RenderRig, Tracker

PILOT_SEEDS = (11, 21)
TEST_SEEDS = (31, 41, 51, 61)
GAP_GRID_MM = (0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 4.0, 6.0, 8.0)
FORCE_THRESHOLD_N = 0.05
CAMERA_XYZ = (0.54, 0.22, 0.78)
STRIDE = 6
EVENT_TOLERANCE_S = 0.201
RETREAT_WINDOW_S = (5.0, 5.75, 6.15)
PROTOCOL = 'srtp-image-tcp-contact-v1'


def planar_gap_mm(cube_pose, tcp, tool_width_m, cube_side_m=CUBE_M):
    """Exact 2D distance from TCP front-face segment to the oriented square, not force."""
    if cube_pose is None:
        return None
    tcp = np.asarray(tcp, dtype=float)
    xy = np.array([cube_pose.x_m, cube_pose.y_m], float)
    yaw = float(cube_pose.yaw_rad)
    if (tcp.shape != (4, 4) or not np.isfinite(tcp).all() or not np.isfinite(xy).all()
            or not np.isfinite([yaw, tool_width_m, cube_side_m]).all()
            or min(tool_width_m, cube_side_m) <= 0):
        raise ValueError('Invalid face or cube geometry')
    a_world = tcp[:2, 3] - tcp[:2, 1] * (tool_width_m / 2)
    b_world = tcp[:2, 3] + tcp[:2, 1] * (tool_width_m / 2)
    c, s = np.cos(yaw), np.sin(yaw)
    # Row vectors turn world coordinates into the cube coordinate system.
    axes = np.array([[c, -s], [s, c]])
    a = (a_world - xy) @ axes
    b = (b_world - xy) @ axes
    d = b - a
    half = cube_side_m / 2
    lo, hi = 0.0, 1.0
    for coord, delta in zip(a, d):
        if abs(delta) < 1e-14:
            if abs(coord) > half:
                lo, hi = 1.0, 0.0
                break
        else:
            t0, t1 = sorted(((-half-coord)/delta, (half-coord)/delta))
            lo, hi = max(lo, t0), min(hi, t1)
            if lo > hi:
                break
    if lo <= hi:
        return 0.0
    endpoint = min(np.linalg.norm(np.maximum(np.abs(p) - half, 0.0)) for p in (a, b))
    corners = np.array([[-1, -1], [-1, 1], [1, 1], [1, -1]], dtype=float) * half
    d2 = float(d @ d)
    if d2 == 0:
        return float(endpoint * 1000)
    closest_segment = a + np.clip((corners - a) @ d / d2, 0., 1.)[:, None] * d
    corner = np.min(np.linalg.norm(corners - closest_segment, axis=1))
    return float(min(endpoint, corner) * 1000)


def classify(gap_mm, threshold_mm):
    return None if gap_mm is None else bool(gap_mm <= threshold_mm)


def confusion(rows, threshold_mm):
    counts = dict(tp=0, tn=0, fp=0, fn=0, unknown_contact=0, unknown_separation=0)
    for row in rows:
        truth, prediction = row['truth_force_contact'], classify(row['gap_mm'], threshold_mm)
        if prediction is None:
            counts['unknown_contact' if truth else 'unknown_separation'] += 1
        else:
            counts['tp' if truth and prediction else 'tn' if not truth and not prediction
                   else 'fp' if prediction else 'fn'] += 1
    tp, tn, fp, fn, uc, us = counts.values()
    n, valid = len(rows), tp + tn + fp + fn
    ratio = lambda a, b: a / b if b else None
    tpr, tnr = ratio(tp, tp + fn), ratio(tn, tn + fp)
    counts.update(n=n, valid=valid, coverage=ratio(valid, n), accuracy_valid=ratio(tp + tn, valid),
                  accuracy_unknown_not_correct=ratio(tp + tn, n), precision_contact_valid=ratio(tp, tp + fp),
                  recall_contact_valid=tpr, recall_separation_valid=tnr,
                  balanced_accuracy_valid=(tpr + tnr) / 2 if tpr is not None and tnr is not None else None)
    return counts


def fit_threshold(rows):
    scored = [(value, confusion(rows, value)) for value in GAP_GRID_MM]
    if any(c['balanced_accuracy_valid'] is None for _, c in scored):
        raise ValueError('Pilot accepted rows must contain both truth classes')
    best, _ = max(scored, key=lambda item: (item[1]['balanced_accuracy_valid'], -item[0]))
    return best, [{'threshold_mm': value, **counts} for value, counts in scored]


def event_counts(rows, threshold_mm):
    """Offline event audit; neighboring valid samples only, never bridge unknown."""
    expected, predicted = {'loss': [], 'recontact': []}, {'loss': [], 'recontact': []}
    unknown = {'loss': 0, 'recontact': 0}
    for a, b in zip(rows, rows[1:]):
        if not (0 < b['sim_time_s'] - a['sim_time_s'] <= EVENT_TOLERANCE_S
                and b['frame'] - a['frame'] == STRIDE):
            raise ValueError('Event input must use intact strictly ordered episode sampling grid')
        truth_a, truth_b = a['truth_force_contact'], b['truth_force_contact']
        pred_a, pred_b = classify(a['gap_mm'], threshold_mm), classify(b['gap_mm'], threshold_mm)
        present = pred_a is not None and pred_b is not None
        if truth_a != truth_b:
            kind = 'recontact' if truth_b else 'loss'
            if present:
                expected[kind].append(b['sim_time_s'])
            else:
                unknown[kind] += 1
        if present and pred_a != pred_b:
            predicted['recontact' if pred_b else 'loss'].append(b['sim_time_s'])
    answer = {}
    for kind in expected:
        # Order-preserving one-to-one matching of same-kind events within one frame.
        actual, seen = expected[kind], predicted[kind]
        i = j = 0
        delays = []
        while i < len(actual) and j < len(seen):
            diff = seen[j] - actual[i]
            if abs(diff) <= EVENT_TOLERANCE_S:
                # Prefer the nearest subsequent candidate when both could match.
                if j + 1 < len(seen) and abs(seen[j + 1] - actual[i]) < abs(diff):
                    j += 1
                    continue
                delays.append(diff)
                i += 1
                j += 1
            elif diff < 0:
                j += 1
            else:
                i += 1
        answer[kind] = dict(observable_truth=len(actual), truth_with_missing_boundary=unknown[kind],
                            predicted=len(seen), matched=len(delays), unmatched_truth=len(actual)-len(delays),
                            unmatched_prediction=len(seen)-len(delays), signed_delay_s=delays)
    return answer


class Retreat(ScriptedPush):
    """Diagnostic interruption on a fixed timeline; not a proposed pushing policy."""

    def __call__(self, observation):
        t = observation.timestamp
        start, first_stop, resume = RETREAT_WINDOW_S
        if start <= t < resume:
            target = np.array([-0.060 if t < first_stop else 0.0, 0.0, 0.0])
            self.previous += np.clip(target - self.previous, [-.006, -.006, -2.5], [.006, .006, 2.5])
            return np.r_[self.arm, self.previous]
        return super().__call__(observation)


def same_frame_truth(sim, scratch):
    """Recompute dynamic constraints at the saved post-integration pose on private data."""
    source = sim.data
    scratch.time = source.time
    for name in ('qpos', 'qvel', 'ctrl', 'act', 'qacc_warmstart', 'qfrc_applied',
                 'xfrc_applied', 'mocap_pos', 'mocap_quat', 'eq_active'):
        getattr(scratch, name)[:] = getattr(source, name)
    mujoco.mj_forward(sim.model, scratch)
    faces = {sim.model.body(name).id for name in sim.tool.contact_bodies}
    normal_n, manifold = 0.0, False
    wrench = np.zeros(6)
    for idx, entry in enumerate(scratch.contact):
        a, b = entry.geom
        if a != sim.object_geom and b != sim.object_geom:
            continue
        if int(sim.model.geom_bodyid[b if a == sim.object_geom else a]) not in faces:
            continue
        manifold = True
        mujoco.mj_contactForce(sim.model, scratch, idx, wrench)
        normal_n += max(float(wrench[0]), 0.0)
    return sim.tcp_pose(data=scratch), manifold, normal_n


def rgb_png(path, rgb):
    ok, encoded = cv2.imencode('.png', cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    if not ok:
        raise RuntimeError('PNG encoding failed')
    with path.open('xb') as stream:
        stream.write(encoded.tobytes())


def write_json(path, data):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write('\n')


class Episode:
    def __init__(self, output, stress):
        self.output = output
        self.stress = stress
        self.rig = None
        self.tracker = Tracker()
        self.rows = []
        self.saved = set()

    def observe(self, sim, frame, sample):
        if frame % STRIDE:
            return
        if self.rig is None:
            self.rig = RenderRig(self.output / 'simulation/model/scene.xml', camera_xyz=CAMERA_XYZ)
            self.scratch = mujoco.MjData(sim.model)
            cal_rgb = self.rig.render(sim.data.qpos)
            self.cal = self.tracker.calibrate(cal_rgb, self.rig.pinhole)
            rgb_png(self.output / 'calibration.png', cal_rgb)
            write_json(self.output / 'calibration.json',
                       {'pinhole': asdict(self.rig.pinhole), 'K': self.cal.pinhole.K.tolist(),
                        'camera_xyz_setting_m': CAMERA_XYZ,
                        'T_world_camera_cv': self.cal.T_world_camera.tolist(),
                        'reprojection_rms_px': self.cal.rms_px,
                        'distortion': 'none'})
        tcp, manifold, normal_n = same_frame_truth(sim, self.scratch)
        common = {'frame': frame, 'sim_time_s': float(sample['timestamp']),
                  'truth_manifold': manifold, 'truth_normal_n': normal_n,
                  'truth_force_contact': normal_n >= FORCE_THRESHOLD_N, 'tcp_world': tcp.tolist()}
        # Paired masking only at predetermined sample blocks; physics is unchanged.
        occluded = self.stress and (frame // STRIDE) % 19 in (8, 9, 10)
        for masked in (False, True) if occluded else (False,):
            start = perf_counter_ns()
            rgb = self.rig.render(sim.data.qpos, occluded=masked)
            rendered = perf_counter_ns()
            pose = self.tracker.estimate(rgb, self.cal)
            gap = planar_gap_mm(pose, tcp, sim.tool.width_m)
            done = perf_counter_ns()
            item = {**common, 'mask': masked, 'pose': None if pose is None else asdict(pose), 'gap_mm': gap,
                    'render_ms': (rendered-start)/1e6, 'pose_and_gap_ms': (done-rendered)/1e6,
                    'pipeline_ms': (done-start)/1e6}
            key = ('mask' if masked else 'clean', 'present' if pose is not None else 'unknown',
                   'load' if common['truth_force_contact'] else 'no_load')
            if key not in self.saved:
                path = self.output / ('sample-' + '-'.join(key) + '.png')
                rgb_png(path, rgb)
                item['image_sample'] = path.name
                self.saved.add(key)
            self.rows.append(item)

    def run(self, seed, retreat):
        try:
            physics = run_case('T5', self.output / 'simulation', tool='plate', seed=seed,
                               observer=self.observe, controller_factory=Retreat if retreat else None)
        finally:
            if self.rig is not None:
                self.rig.close()
        if not self.rows:
            raise RuntimeError('No image rows')
        with (self.output / 'frames.jsonl').open('x', encoding='utf-8') as stream:
            for row in self.rows:
                stream.write(json.dumps(row, allow_nan=False) + '\n')
        return self.rows, physics


def views(rows):
    clean = [row for row in rows if not row['mask']]
    masked = {row['frame']: row for row in rows if row['mask']}
    stress = [masked.get(row['frame'], row) for row in clean]
    return clean, stress, [row for row in clean if row['frame'] in masked], list(masked.values())


def run_study(output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    pilot, cases = [], []
    for seed in PILOT_SEEDS:
        for condition in ('normal', 'retreat'):
            path = output / f'pilot-{seed}-{condition}'
            path.mkdir()
            rows, _ = Episode(path, stress=False).run(seed, condition == 'retreat')
            pilot.extend(rows)
    threshold, grid = fit_threshold(pilot)
    freeze = output / 'threshold-freeze.json'
    write_json(freeze, {'protocol': PROTOCOL, 'chosen_gap_mm': threshold,
                        'pilot_seeds': PILOT_SEEDS, 'test_seeds': TEST_SEEDS,
                        'selection': 'maximum accepted pilot balanced accuracy; minimum threshold breaks ties',
                        'pilot_grid': grid})
    frozen_hash = hashlib.sha256(freeze.read_bytes()).hexdigest()
    all_clean, all_stress, paired_clean, paired_mask = [], [], [], []
    for seed in TEST_SEEDS:
        for condition in ('normal', 'retreat'):
            path = output / f'test-{seed}-{condition}'
            path.mkdir()
            rows, physics = Episode(path, stress=True).run(seed, condition == 'retreat')
            clean, stress, paired, masked = views(rows)
            all_clean += clean
            all_stress += stress
            paired_clean += paired
            paired_mask += masked
            cases.append(dict(seed=seed, condition=condition, samples=len(clean), physics_frames=physics['frames'],
                              clean=confusion(clean, threshold), stress=confusion(stress, threshold),
                              clean_events=event_counts(clean, threshold),
                              stress_events=event_counts(stress, threshold)))
    if hashlib.sha256(freeze.read_bytes()).hexdigest() != frozen_hash:
        raise RuntimeError('Threshold changed during held-out runs')
    keys = ('render_ms', 'pose_and_gap_ms', 'pipeline_ms')
    timing = {key: {'median': float(np.median([r[key] for r in all_clean])),
                    'p95': float(np.percentile([r[key] for r in all_clean], 95))} for key in keys}
    report = {'protocol': PROTOCOL, 'scope': 'T5 MuJoCo rigid plate, real rendered RGB, calibrated cube pose, exact simulated TCP input, offline; no force estimation or controller',
              'pilot_seeds': PILOT_SEEDS, 'test_seeds': TEST_SEEDS, 'threshold_sha256': frozen_hash,
              'chosen_gap_mm': threshold, 'normal_force_threshold_n': FORCE_THRESHOLD_N,
              'sample_stride_control_frames': STRIDE, 'event_tolerance_s': EVENT_TOLERANCE_S,
              'clean': confusion(all_clean, threshold), 'stress': confusion(all_stress, threshold),
              'paired_same_pose_clear': confusion(paired_clean, threshold),
              'paired_same_pose_mask': confusion(paired_mask, threshold),
              'clean_timing_ms_compute_only': timing, 'episodes': cases,
              'software': {'python': sys.version.split()[0], 'opencv': cv2.__version__,
                           'mujoco': mujoco.__version__, 'numpy': np.__version__}}
    write_json(output / 'summary.json', report)
    return report


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New path for reproducible outputs')
    args = parser.parse_args()
    result = run_study(args.output.resolve())
    print(json.dumps({k: v for k, v in result.items() if k != 'episodes'}, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
