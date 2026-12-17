"""Audit virtual ArUco observations during a local LeKiwi push. No physical cameras."""
from argparse import ArgumentParser
from dataclasses import asdict
import json
from pathlib import Path
import sys
from time import perf_counter_ns

import cv2
import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.pushing import push_demo
from srtp_lekiwi.vision_benchmark import (CAMERA, CUBE_M, FLOOR_Z, INK_Z, MARKER_ID,
                                         MARKER_M, REFERENCES, REFERENCE_M, Pose, RenderRig,
                                         Tracker, pose_error)


def _truth(sim):
    # qpos is the post-step state copied to the renderer. xmat/xpos on the
    # source may still refer to the previous integration step.
    address = sim.model.jnt_qposadr[sim.model.body_jntadr[sim.object]]
    x, y, _, w, qx, qy, qz = sim.data.qpos[address:address + 7]
    yaw = np.arctan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz))
    return Pose(float(x), float(y), float(yaw))


def _calibration_report(rig, calibration):
    camera = rig.data.camera(CAMERA)
    actual = np.eye(4)
    actual[:3, 3] = camera.xpos
    actual[:3, :3] = camera.xmat.reshape(3, 3) @ np.diag([1., -1., -1.])
    estimated = calibration.T_world_camera
    cosine = (np.trace(actual[:3, :3].T @ estimated[:3, :3]) - 1) / 2
    return {'camera': CAMERA, 'pinhole': asdict(calibration.pinhole), 'distortion': 'none',
            'K': calibration.pinhole.K.tolist(),
            'reference_centres_xy_m': REFERENCES, 'reference_side_m': REFERENCE_M,
            'floor_z_m': FLOOR_Z, 'tag_height_above_surface_m': INK_Z,
            'target_id': MARKER_ID, 'target_side_m': MARKER_M, 'cube_side_m': CUBE_M,
            'T_world_camera_cv': estimated.tolist(), 'T_world_camera_cv_true': actual.tolist(),
            'reprojection_rms_px': calibration.rms_px,
            'camera_position_error_mm': float(1000 * np.linalg.norm(actual[:3, 3] - estimated[:3, 3])),
            'camera_rotation_error_deg': float(np.rad2deg(np.arccos(np.clip(cosine, -1., 1.))))}


def _stats(rows, key):
    values = [r[key] for r in rows if r[key] is not None]
    if not values:
        return None
    return dict(mean=float(np.mean(values)), median=float(np.median(values)),
                p95=float(np.percentile(values, 95)), worst=float(np.max(values)))


def _summarize(rows):
    n = len(rows)
    hits = sum(row['estimate'] is not None for row in rows)
    return {'frames': n, 'tracked': hits, 'missed': n - hits,
            'tracked_fraction': hits / n, 'miss_fraction': (n - hits) / n,
            'tilt_corrected': sum(row['tilt_corrected'] for row in rows),
            'upright_position_mm': _stats(rows, 'upright_position_mm'),
            'upright_heading_deg': _stats(rows, 'upright_heading_deg'),
            **{key: _stats(rows, key) for key in
               ('position_mm', 'heading_deg', 'prepare_ms', 'render_ms', 'estimate_ms', 'total_ms')}}


def _save_rgb(path, rgb):
    data = cv2.imencode('.png', cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))[1]
    with path.open('xb') as stream:
        stream.write(data.tobytes())


class Audit:
    def __init__(self, output, scene, stride, camera_side):
        self.camera_xyz = (.54, .22 if camera_side == "opposite" else -.30, .78)
        self.output = output
        self.scene = scene
        self.stride = stride
        self.tracker = Tracker()
        self.rig = None
        self.rows = []
        self.source_frames = 0

    def observe(self, sim, *_):
        frame = self.source_frames
        self.source_frames += 1
        if frame % self.stride:
            return
        if self.rig is None:
            self.rig = RenderRig(self.scene, camera_xyz=self.camera_xyz)
            calibration_rgb = self.rig.render(sim.data.qpos)
            _save_rgb(self.output / 'calibration.png', calibration_rgb)
            self.calibration = self.tracker.calibrate(calibration_rgb, self.rig.pinhole)
            self.calibration_info = _calibration_report(self.rig, self.calibration)
        self._sample(sim, frame, False)
        if frame % (self.stride * 6) == 0:
            self._sample(sim, frame, True)

    def _sample(self, sim, frame, occluded):
        start = perf_counter_ns()
        self.rig.prepare(sim.data.qpos, occluded=occluded)
        prepared = perf_counter_ns()
        rgb = self.rig.capture()
        rendered = perf_counter_ns()
        estimate, flat = self.tracker.measure(rgb, self.calibration)
        end = perf_counter_ns()
        truth = _truth(sim)
        distance, heading = pose_error(estimate, truth) if estimate is not None else (None, None)
        base_mm, base_deg = pose_error(flat, truth) if flat is not None else (None, None)
        row = dict(frame=frame, sim_time_s=float(sim.data.time), occluded=occluded,
                   truth=asdict(truth), estimate=asdict(estimate) if estimate else None,
                   tilt_corrected=estimate is not flat, upright=asdict(flat) if flat else None,
                   upright_position_mm=base_mm, upright_heading_deg=base_deg,
                   position_mm=distance, heading_deg=heading, prepare_ms=(prepared - start) / 1e6,
                   render_ms=(rendered - prepared) / 1e6,
                   estimate_ms=(end - rendered) / 1e6, total_ms=(end - start) / 1e6)
        self.rows.append(row)
        if frame == 0 and occluded:
            _save_rgb(self.output / 'occluded.png', rgb)
        if not occluded:
            self.last_rgb = rgb.copy()

    def finish(self):
        regular = [r for r in self.rows if not r['occluded']]
        masked = [r for r in self.rows if r['occluded']]
        if not regular:
            raise RuntimeError('No simulation frames received')
        _save_rgb(self.output / 'last.png', self.last_rgb)
        with (self.output / 'frames.jsonl').open('x', encoding='utf-8') as stream:
            for row in self.rows:
                stream.write(json.dumps(row, allow_nan=False) + '\n')
        return dict(calibration=self.calibration_info, source_frames=self.source_frames,
                    sampled_every_n_frames=self.stride, clean=_summarize(regular),
                    paired_occlusion_every_six_samples=_summarize(masked))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True, help='New, non-existing run directory')
    parser.add_argument('--stride', type=int, default=6, help='Sample every N control frames')
    parser.add_argument('--tool', choices=('claw', 'plate', 'compliant'), default='compliant')
    parser.add_argument('--source', choices=['push', 'T1', 'T2', 'T3', 'T4', 'T5', 'T6'], default='push')
    parser.add_argument('--camera-side', choices=('default', 'opposite'), default='default',
                        help='Fixed camera at world Y = -0.30 or +0.22 m; recalibrated on frame 0')
    args = parser.parse_args()
    if args.stride < 1:
        parser.error('--stride must be at least one')
    args.output.mkdir(parents=True, exist_ok=False)
    cv2.setNumThreads(1)
    run = args.output / 'simulation'
    scene = run / 'scene.xml' if args.source == 'push' else run / 'model' / 'scene.xml'
    audit = Audit(args.output, scene, args.stride, args.camera_side)
    try:
        if args.source == 'push':
            push_demo(run, tool=args.tool, on_frame=audit.observe)
        else:
            from srtp_lekiwi.push_tasks import TASKS, run_case
            run_case(TASKS[args.source], run, tool=args.tool, seed=0, observer=audit.observe)
        result = audit.finish()
    finally:
        if audit.rig is not None:
            audit.rig.close()
    result.update(source=args.source, tool=args.tool, seed=0,
                  scope='MuJoCo RGB only; not a hardware test, real-time stream or visual control loop.',
                  versions={'python': sys.version.split()[0], 'opencv': cv2.__version__,
                            'mujoco': mujoco.__version__, 'numpy': np.__version__})
    with (args.output / 'summary.json').open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps(result, indent=2, allow_nan=False))
    if not result['clean']['tracked']:
        raise SystemExit('No cube tag detected; inspect summary.json and the rendered frames')


if __name__ == '__main__':
    main()
