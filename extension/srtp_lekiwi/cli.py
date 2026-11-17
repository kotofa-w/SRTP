import argparse
import json
from pathlib import Path
import time
from contextlib import nullcontext

import mujoco
import mujoco.viewer

from .simulation import Simulation, control_check


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['check', 'viewer', 'teleop', 'push', 'collect', 'dataset', 'train', 'evaluate'])
    parser.add_argument('--output', type=Path, default=Path.home()/'projects'/'srtp-lekiwi'/'runs')
    parser.add_argument('--seconds', type=float, default=0, help='0 keeps the viewer open until closed')
    parser.add_argument('--dataset', type=Path)
    parser.add_argument('--record', type=Path)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--show', action='store_true', help='Show physical pushing in the WSLg viewer')
    parser.add_argument('--input', choices=['terminal','window'], default='terminal')
    parser.add_argument('--target-distance', type=float, default=.05, help='World +X progress target in meters')
    parser.add_argument('--lateral-tolerance', type=float, default=.02, help='Maximum world-Y deviation in meters')
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if args.mode == 'evaluate':
        from .evaluation import evaluate
        if args.dataset is None:
            parser.error('--dataset is required')
        print(json.dumps(evaluate(args.dataset, args.output/'evaluation.json',
            target_distance=args.target_distance, lateral_tolerance=args.lateral_tolerance), indent=2))
        return
    if args.mode == 'collect':
        from .data import collect_scripted
        print(json.dumps(collect_scripted(args.output), indent=2))
        return
    if args.mode == 'push':
        from .pushing import push_demo
        push_viewer = None
        def show_frame(sim):
            nonlocal push_viewer
            if push_viewer is None:
                push_viewer = mujoco.viewer.launch_passive(sim.model, sim.data)
                push_viewer.cam.lookat[:] = [.3, 0., .0]
                push_viewer.cam.distance = 1.2
                push_viewer.cam.azimuth = 135
                push_viewer.cam.elevation = -25
            if not push_viewer.is_running():
                raise KeyboardInterrupt('Pushing viewer closed')
            push_viewer.sync()
            time.sleep(1/30)
        try:
            result = push_demo(args.output, seed=args.seed, on_frame=show_frame if args.show else None)
            print(json.dumps(result, indent=2))
        finally:
            if push_viewer is not None:
                push_viewer.close()
        return
    if args.mode == 'dataset':
        from .data import export_lerobot
        if args.dataset is None:
            parser.error('--dataset is required')
        print(json.dumps(export_lerobot(args.dataset, args.output/'lerobot'), indent=2))
        return
    if args.mode == 'train':
        from .learning import train
        if args.dataset is None:
            parser.error('--dataset is required')
        print(json.dumps(train(args.dataset, args.output/'bc', seed=args.seed), indent=2))
        return
    if args.mode == 'check':
        results = control_check(args.output/'control-check')
        (args.output/'control-check.json').write_text(json.dumps(results, indent=2)+'\n')
        print(json.dumps(results, indent=2))
        return
    sim = Simulation(args.output/'viewer')
    controller = None
    if args.mode == 'teleop':
        from .teleoperation import KeyboardController
        controller = KeyboardController()
        print('CLI TELEOP: WASD move, ZX turn, GT/YH/UJ/IK/OL/P; arm, RF speed, Q exit. Keep focus in the terminal.', flush=True)
    rows = []
    terminal_context = nullcontext(None)
    if controller and args.input == 'terminal':
        from .teleoperation import TerminalKeyboard
        terminal_context = TerminalKeyboard()
    with terminal_context as terminal, mujoco.viewer.launch_passive(sim.model, sim.data,
             key_callback=controller.on_key if controller and args.input == 'window' else None) as viewer:
        viewer.cam.lookat[:] = [.15, 0., .1]
        viewer.cam.distance = 1.3
        viewer.cam.azimuth = 135
        viewer.cam.elevation = -25
        started = time.monotonic()
        while viewer.is_running() and (not args.seconds or time.monotonic()-started < args.seconds):
            if terminal:
                terminal.poll(controller)
            if controller and controller.stopped:
                break
            tick = time.monotonic()
            action = sim.send_action(controller.get_action()) if controller else sim.action.copy()
            rows.append((sim.get_observation(), action))
            sim.step()
            viewer.sync()
            time.sleep(max(0, 1/30-(time.monotonic()-tick)))
    if args.record:
        from .data import save_trajectory
        save_trajectory(args.record, rows, source='keyboard' if controller else 'passive-viewer')
    if controller:
        (args.output/'keyboard-events.json').write_text(json.dumps(controller.events, indent=2)+'\n')
    print('VIEWER_CLOSED_CLEANLY')


if __name__ == '__main__':
    main()
