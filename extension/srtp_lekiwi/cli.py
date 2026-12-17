import argparse
import json
import math
import os
from pathlib import Path
import time
from contextlib import nullcontext

import mujoco
import mujoco.viewer

from .simulation import Simulation, control_check
from .tools import ToolSpec, decode_tool_spec, tool_names


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['check', 'viewer', 'teleop', 'push', 'collect', 'dataset', 'train', 'evaluate', 'rollout'])
    parser.add_argument('--output', type=Path)
    parser.add_argument('--tool', choices=tool_names(),
                        help='Simulation tool (default claw, or inferred from rollout checkpoint)')
    parser.add_argument('--tool-spec', help=argparse.SUPPRESS)
    parser.add_argument('--plate-mm', type=float, nargs=3, metavar=('WIDTH', 'HEIGHT', 'THICKNESS'))
    parser.add_argument('--plate-mass-g', type=float)
    parser.add_argument('--plate-friction', type=float)
    parser.add_argument('--seconds', type=float, default=0,
                        help='0 keeps the viewer open or uses the default 7.8s rollout')
    parser.add_argument('--dataset', type=Path)
    parser.add_argument('--checkpoint', type=Path, help='Local BC checkpoint for rollout')
    parser.add_argument('--record-3d', action='store_true',
                        help='Rollout only: save exact poses and portable native scene')
    parser.add_argument('--no-auto-stop', action='store_true', help='Rollout only: run the unassisted policy')
    parser.add_argument('--unload-stop', action='store_true',
                        help='With estimated alignment: gradually relieve pressure with the selected calibration after stopping')
    parser.add_argument('--filtered-stop', action='store_true',
                        help='With stop unloading: filter displacement and confirm for two frames')
    assist = parser.add_mutually_exclusive_group()
    assist.add_argument('--estimated-alignment', action='store_true',
                        help='Straight push rollout: estimate TCP Y from base pose and fixed reach')
    assist.add_argument('--alignment-assist', action='store_true',
                        help='Straight push rollout: correct yaw, align TCP and slow near target')
    assist.add_argument('--forward-assist', action='store_true',
                        help='Straight push rollout: enforce 44 mm/s when aligned within 3 mm')
    parser.add_argument('--contact-window-steps', nargs=2, type=int, metavar=('FIRST', 'LAST'),
                        help='Rollout only: fixed 1-based physics steps, both endpoints included')
    parser.add_argument('--initial-object-y-offset-m', type=float,
                        help='Rollout only: signed initial cube shift on world Y, in meters')
    parser.add_argument('--record', type=Path)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--device', choices=('cpu', 'cuda'), help='Training only (default cuda)')
    parser.add_argument('--show', action='store_true', help='Show physical pushing in the WSLg viewer')
    parser.add_argument('--input', choices=['terminal','window'], default='terminal')
    parser.add_argument('--scene', choices=['default', 'push'], default='default',
                        help='Shared scripted push starting state for teleoperation')
    parser.add_argument('--target-distance', type=float, default=.05, help='World +X progress target in meters')
    parser.add_argument('--lateral-tolerance', type=float, default=.02, help='Maximum world-Y deviation in meters')
    args = parser.parse_args()
    if args.device and args.mode != 'train':
        parser.error('--device requires train')
    if args.tool_spec:
        try:
            spec = decode_tool_spec(args.tool_spec)
        except ValueError as exc:
            parser.error(str(exc))
        if args.tool and args.tool != spec.name:
            parser.error('--tool and --tool-spec refer to different end effectors')
        if any(value is not None for value in (args.plate_mm, args.plate_mass_g, args.plate_friction)):
            parser.error('--tool-spec and separate plate overrides cannot be combined')
        args.tool = spec
    if args.tool and args.mode in ('train', 'dataset', 'evaluate'):
        parser.error('The tool is determined by dataset metadata')
    if any(x is not None for x in (args.plate_mm, args.plate_mass_g, args.plate_friction)):
        if args.tool != 'plate':
            parser.error('Plate parameters require --tool plate')
        params = {}
        if args.plate_mm is not None:
            params.update(zip(('width_m', 'height_m', 'thickness_m'),
                              (v / 1000 for v in args.plate_mm)))
        if args.plate_mass_g is not None:
            params['mass_kg'] = args.plate_mass_g / 1000
        if args.plate_friction is not None:
            params['friction'] = args.plate_friction
        try:
            args.tool = ToolSpec('plate', **params)
        except ValueError as exc:
            parser.error(str(exc))
    if args.scene == 'push' and args.mode != 'teleop':
        parser.error('--scene push is only supported for teleop')
    if args.record:
        if args.mode not in ('teleop', 'viewer'):
            parser.error('--record is only supported for teleop/viewer')
        from .data import check_trajectory_path
        check_trajectory_path(args.record)
    if args.filtered_stop and not args.unload_stop:
        parser.error('--filtered-stop requires --unload-stop')
    if args.unload_stop and not args.estimated_alignment:
        parser.error('--unload-stop requires --estimated-alignment')
    if args.estimated_alignment and (args.mode != 'rollout' or args.no_auto_stop):
        parser.error('--estimated-alignment requires rollout with automatic stopping')
    if args.alignment_assist and (args.mode != 'rollout' or args.no_auto_stop):
        parser.error('--alignment-assist requires rollout with automatic stopping')
    if args.forward_assist and (args.mode != 'rollout' or args.no_auto_stop):
        parser.error('--forward-assist requires rollout with automatic stopping')
    if args.record_3d and args.mode != 'rollout':
        parser.error('--record-3d is only supported for rollout')
    if args.no_auto_stop and args.mode != 'rollout':
        parser.error('--no-auto-stop is only supported for rollout')
    if args.checkpoint is not None and args.mode != 'rollout':
        parser.error('--checkpoint is only supported for rollout')
    if args.contact_window_steps is not None:
        first, last = args.contact_window_steps
        if args.mode != 'rollout' or not 1 <= first <= last:
            parser.error('--contact-window-steps requires rollout and 1 <= FIRST <= LAST')
    if args.initial_object_y_offset_m is not None and (
            args.mode != 'rollout' or not math.isfinite(args.initial_object_y_offset_m)):
        parser.error('--initial-object-y-offset-m requires rollout and a finite offset in meters')
    if args.mode == 'rollout':
        from .rollout import rollout_checkpoint
        if args.checkpoint is None or args.output is None:
            parser.error('rollout requires --checkpoint and a fresh --output directory')
        print(json.dumps(rollout_checkpoint(args.checkpoint, args.output,
            duration=args.seconds or 7.8, target_distance=args.target_distance,
            auto_stop=not args.no_auto_stop, tool=args.tool, record_3d=args.record_3d,
            forward_assist=args.forward_assist,
            alignment_assist=args.alignment_assist,
            estimated_alignment=args.estimated_alignment,
            unload_stop=args.unload_stop,
            filtered_stop=args.filtered_stop,
            lateral_tolerance=args.lateral_tolerance,
            contact_window_steps=args.contact_window_steps,
            initial_object_y_offset_m=args.initial_object_y_offset_m), indent=2))
        return
    args.output = args.output or Path(os.environ.get('SRTP_LEKIWI_ROOT') or Path.home()/'projects'/'srtp-lekiwi')/'runs'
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
        print(json.dumps(collect_scripted(args.output, tool=args.tool), indent=2))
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
            result = push_demo(args.output, seed=args.seed, tool=args.tool,
                               on_frame=show_frame if args.show else None)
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
        print(json.dumps(train(args.dataset, args.output/'bc', device=args.device or 'cuda', seed=args.seed), indent=2))
        return
    if args.mode == 'check':
        results = control_check(args.output/'control-check', tool=args.tool)
        (args.output/'control-check.json').write_text(json.dumps(results, indent=2)+'\n')
        print(json.dumps(results, indent=2))
        return
    sim = Simulation(args.output/'viewer', tool=args.tool)
    if args.scene == 'push':
        from .pushing import prepare_push_scene
        prepare_push_scene(sim)
    controller = None
    if args.mode == 'teleop':
        from .teleoperation import KeyboardController
        controller = KeyboardController(initial_arm=sim.action[:6])
        if args.scene == 'push':
            controller.speed = .04
        arm_keys = 'GT/YH/UJ/IK/OL' + ('/P;' if len(sim.arm_actuators) == 6 else '')
        print(f'CLI TELEOP: WASD move, ZX turn, {arm_keys} arm, RF speed, Q exit. Keep focus in the terminal.', flush=True)
    rows = []
    terminal_context = nullcontext(None)
    if controller and args.input == 'terminal':
        from .teleoperation import TerminalKeyboard
        terminal_context = TerminalKeyboard()
    termination = 'error'
    try:
        with terminal_context as terminal, mujoco.viewer.launch_passive(sim.model, sim.data,
                 key_callback=controller.on_key if controller and args.input == 'window' else None) as viewer:
            viewer.cam.lookat[:] = [.3, 0., 0.] if args.scene == 'push' else [.15, 0., .1]
            viewer.cam.distance = 1.2 if args.scene == 'push' else 1.3
            viewer.cam.azimuth = 135
            viewer.cam.elevation = -25
            viewer.sync()
            if controller:
                print('TELEOP_READY: keep keyboard focus in the terminal; Q saves and exits.', flush=True)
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
            termination = ('q' if controller and controller.stopped else
                           'window_closed' if not viewer.is_running() else 'time_limit')
    except KeyboardInterrupt:
        termination = 'keyboard_interrupt'
    finally:
        stopped = sim.send_action(list(sim.action[:6]) + [0., 0., 0.])
        if rows:
            from .data import append_final_frame
            append_final_frame(rows, sim.get_observation(), stopped)
        if args.record and rows:
            from .data import save_trajectory
            save_trajectory(args.record, rows, source='keyboard' if controller else 'passive-viewer',
                metadata={'scene': args.scene, 'tool': sim.tool.to_dict(), 'input': args.input if controller else None,
                          'termination': termination, 'operator_verified': False,
                          'key_event_count': len(controller.events) if controller else 0,
                          'scope': 'Input source only; human operation and demonstration quality require review.'})
            print(f'TRAJECTORY_SAVED: {args.record}', flush=True)
    if controller:
        (args.output/'keyboard-events.json').write_text(json.dumps(controller.events, indent=2)+'\n')
    print('VIEWER_CLOSED_CLEANLY')


if __name__ == '__main__':
    main()
