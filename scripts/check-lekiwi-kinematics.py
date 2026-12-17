"""Scoped reproducible FK/IK, geometric workspace, and dynamic compensation checks."""
import argparse
import csv
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time

import mujoco
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.kinematics import Kinematics, rotation_error
from srtp_lekiwi.pushing import prepare_push_scene
from srtp_lekiwi.simulation import Simulation
from srtp_lekiwi.tools import tool_names


DT = .033
STEPS = 72


def dynamic_probe(output, tool, speed, compensate):
    sim = Simulation(output, tool=tool)
    prepare_push_scene(sim)
    kin = Kinematics(sim)
    anchor = kin.forward()
    initial_base = kin.frames()['base'][:3, 3].copy()
    initial_arm = kin.joint_positions
    arm = initial_arm.copy()
    jaw = float(sim.get_observation()['state'][5])
    errors, bases, solver_ms = [], [], []
    converged = 0
    for i in range(STEPS):
        envelope = np.sin(np.pi * i / 62.) if i < 62 else 0.
        velocity = speed * envelope * np.array([.013, .025, np.radians(8.)])
        if compensate:
            start = time.perf_counter_ns()
            result = kin.compensate(anchor, velocity, DT, q=arm, max_iterations=24)
            solver_ms.append((time.perf_counter_ns() - start) / 1e6)
            if result.converged:
                arm = result.q_rad
                converged += 1
        sim.send_action(np.r_[np.degrees(arm), jaw, velocity[:2], np.degrees(velocity[2])])
        sim.step(DT)
        errors.append(float(np.linalg.norm(kin.forward()[:3, 3] - anchor[:3, 3])))
        bases.append(kin.frames()['base'][:3, 3].tolist())
    return {
        'scope': 'No deliberate object contact; true MuJoCo wheel plus joint servo motion, no qpos editing.',
        'initial_world_tcp_m': anchor[:3, 3].tolist(),
        'actual_base_travel_m': float(np.linalg.norm(np.asarray(bases[-1])[:2] - initial_base[:2])),
        'tcp_rms_m': float(np.sqrt(np.mean(np.square(errors)))),
        'tcp_max_m': max(errors), 'tcp_terminal_m': errors[-1],
        'successful_compensation_solves': converged if compensate else None,
        'compensation_median_ms_host_observed': float(np.median(solver_ms)) if solver_ms else None,
        'simulated_period_s': DT,
    }


def complete(output, tool, samples):
    sim = Simulation(output / 'model', tool=tool)
    prepare_push_scene(sim)
    k = Kinematics(sim)
    start = k.joint_positions
    poses = [start + d for d in ([.09,-.06,.06,.03,.02], [-.08,.05,-.04,.065,-.03], [.12,-.09,.07,-.05,.07])]
    cases = []
    for q in poses:
        fk = k.forward(q)
        ik = k.solve(fk[:3, 3], fk[:3, :3], q=start)
        cases.append({key: getattr(ik, key) for key in
                      ('converged', 'position_error_m', 'orientation_error_rad', 'iterations')})
    epsilon = 2e-6
    columns = []
    for i in range(len(start)):
        offset = epsilon * np.eye(len(start))[i]
        plus, minus = k.forward(start + offset), k.forward(start - offset)
        columns.append(np.r_[(plus[:3, 3] - minus[:3, 3]) / (2*epsilon),
                             rotation_error(plus[:3, :3], minus[:3, :3]) / (2*epsilon)])
    jac_error = float(np.max(np.abs(np.column_stack(columns) - k.jacobian(start))))
    q, xyz = k.workspace(samples, seed=412)
    with (output / 'workspace-samples.csv').open('w', newline='') as file:
        writer = csv.writer(file)
        writer.writerow(['rotation_rad','pitch_rad','elbow_rad','wrist_pitch_rad','wrist_roll_rad','x_arm_m','y_arm_m','z_arm_m'])
        writer.writerows(np.c_[q, xyz])
    impossible = k.solve([3., 2., 2.], max_iterations=40)
    pairs = []
    for n, speed in enumerate((.75, 1., 1.25)):
        off = dynamic_probe(output / f'pair-{n}-off', tool, speed, False)
        on = dynamic_probe(output / f'pair-{n}-on', tool, speed, True)
        assert off['initial_world_tcp_m'] == on['initial_world_tcp_m']
        pairs.append({'matched_case': n, 'uncompensated': off, 'compensated': on,
                      'rms_ratio': on['tcp_rms_m'] / off['tcp_rms_m'],
                      'passed': on['actual_base_travel_m'] >= .010 and
                      on['tcp_rms_m'] < .4 * off['tcp_rms_m'] and on['tcp_max_m'] < .015 and
                      on['successful_compensation_solves'] >= STEPS - 3})
    return {'tool':sim.tool.to_dict(), 'three_pose_ik':cases, 'jacobian_max_abs_error':jac_error,
            'impossible_target':{'converged':impossible.converged,
                                 'position_error_m':impossible.position_error_m,
                                 'reason':impossible.reason, 'dexterity':asdict(impossible.dexterity)},
            'sampled_workspace':{'samples':samples, 'seed':412, 'reference':'arm',
                                 'xyz_min_m':xyz.min(axis=0).tolist(),'xyz_max_m':xyz.max(axis=0).tolist(),
                                 'radius_quantiles_m':np.quantile(np.linalg.norm(xyz,axis=1),[.05,.5,.95]).tolist(),
                                 'scope':'Geometric samples, not a collision-free envelope or an analytic reach bound.'},
            'paired_world_tcp_compensation':pairs,
            'passed':all(x['converged'] for x in cases) and not impossible.converged and
            jac_error < 2e-6 and all(x['passed'] for x in pairs)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tools', nargs='+', choices=tool_names(), default=list(tool_names()))
    parser.add_argument('--samples', type=int, default=768)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    report = {'scope':'Cloud simulation only; no hardware actuation, servo bandwidth or collision-free guarantees.',
              'mujoco':mujoco.__version__,
              'tools':{name:complete(args.output / name, name, args.samples) for name in args.tools}}
    report['passed'] = all(x['passed'] for x in report['tools'].values())
    (args.output / 'kinematics-proof.json').write_text(json.dumps(report, indent=2) + '\n')
    for name, item in report['tools'].items():
        print(name, 'pass', item['passed'], 'jac error', item['jacobian_max_abs_error'],
              'compensation RMS ratios', [round(pair['rms_ratio'], 4) for pair in item['paired_world_tcp_compensation']])
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
