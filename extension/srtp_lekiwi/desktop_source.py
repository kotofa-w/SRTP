"""Portable MuJoCo model and binary 60 Hz snapshots for a native desktop viewer."""
import argparse
from .tools import decode_tool_spec, tool_names
from contextlib import redirect_stdout
import hashlib
import json
import math
from pathlib import Path
import queue
import secrets
import shutil
import struct
import sys
import threading
import time
import xml.etree.ElementTree as ET

import mujoco
import numpy as np

from .live_session import LIVE_CUBE_SIDES, LiveSession, PERIOD, read_commands
from .simulation import get_scene_path
from .replay3d import copy_scene


HEADER = struct.Struct('<IIQd')
HZ = 60


def snapshot(session, session_id, generation, sequence, origin):
    data = session.sim.data
    return (HEADER.pack(session_id, generation, sequence, float(data.time - origin))
            + np.concatenate((data.qpos, data.qvel, data.act)).astype('<f8').tobytes())


def export_model(session, output):
    """Flatten includes and copy every file dependency into this portable bundle."""
    scene = output / 'scene.xml'
    mujoco.mj_saveLastXML(str(scene), session.sim.model)
    root = ET.parse(scene).getroot()
    # 3.3.6's writer preserves an unnamed default wrapper from the upstream
    # includes, although its parser rejects that wrapper when reading it back.
    for parent in root.iter('default'):
        for child in list(parent):
            if child.tag == 'default' and not child.get('class'):
                index = list(parent).index(child)
                parent.remove(child)
                for nested in reversed(list(child)):
                    parent.insert(index, nested)
    compiler = root.find('compiler')
    directories = {kind: (compiler.get(kind + 'dir', '') if compiler is not None else '')
                   for kind in ('mesh', 'texture')}
    for element in root.iter():
        filename = element.get('file')
        if not filename:
            continue
        source = Path(filename)
        if not source.is_absolute():
            source = Path(directories.get(element.tag, '')) / source
        if not source.is_absolute():
            source = output / 'scene' / source
        if not source.is_file():
            # mj_saveLastXML may flatten an included mesh to its basename and
            # discard the include's meshdir. Resolve it within upstream assets.
            candidates = [path for path in Path(get_scene_path()).parent.rglob(Path(filename).name)
                          if path.is_file()]
            hashes = {hashlib.sha256(path.read_bytes()).hexdigest() for path in candidates}
            if len(hashes) != 1:
                raise ValueError(f'Unresolved or ambiguous model resource: {filename}')
            source = candidates[0]
        source = source.resolve(strict=True)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        relative = Path('assets') / (digest[:16] + source.suffix.lower())
        target = output / relative
        target.parent.mkdir(exist_ok=True)
        if not target.exists():
            shutil.copyfile(source, target)
        element.set('file', relative.as_posix())
    if compiler is not None:
        for attribute in ('meshdir', 'texturedir', 'assetdir'):
            compiler.attrib.pop(attribute, None)
    ET.ElementTree(root).write(scene, encoding='utf-8', xml_declaration=True)
    # Prove the exported model has no dependency on its original source paths.
    portable = mujoco.MjModel.from_xml_path(str(scene))
    model = session.sim.model
    if (portable.nq, portable.nv, portable.na) != (model.nq, model.nv, model.na):
        raise RuntimeError('Portable model dimensions differ from the simulation')
    files = [scene, *sorted((output / 'assets').glob('*'))]
    return {path.relative_to(output).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in files}


def benchmark_segment(seconds, benchmark):
    if not benchmark:
        return 'combined', seconds % 60
    if seconds < 10:
        return 'combined', seconds
    seconds = (seconds - 10) % 180
    return ('base', 'arm', 'combined')[int(seconds // 60)], seconds % 60


def automatic_action(initial, seconds, benchmark=False):
    """Bounded, zero-mean base motion and smooth actuator-driven arm motion."""
    segment, local = benchmark_segment(seconds, benchmark)
    phase = 2 * math.pi * local / 10
    action = initial.copy()
    if segment in ('arm', 'combined'):
        # Starts/ends at the initial pose with zero target velocity.
        swing = .5 * (1 - math.cos(phase))
        action[:5] += np.array([18., 8., 10., -8., 14.]) * swing
    if segment in ('base', 'combined'):
        action[6:] = [.025 * math.sin(phase), .018 * math.sin(2 * phase),
                      8 * math.sin(phase)]
    else:
        action[6:] = 0
    return action


def prepare(output, mode, *, benchmark=False, session_output=None, tool='claw'):
    output.mkdir(parents=True, exist_ok=True)
    if any((output / name).exists() for name in ('manifest.json', 'scene.xml', 'poses.bin', 'scene')):
        raise FileExistsError('Choose a fresh output directory to preserve existing results')
    # A desk session keeps the same WSL sibling-directory checks as the web
    # worker. Only the throwaway portable model belongs on the Windows drive.
    session = LiveSession(session_output or output, mode=mode, preview=False, tool=tool)
    identifier = secrets.randbits(32)
    model = session.sim.model
    manifest = dict(version=mujoco.__version__, tool=session.sim.tool.to_dict(),
                    joints=[mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, index)
                            for index in range(model.njnt)],
                    nq=model.nq, nv=model.nv, na=model.na,
                    files=export_model(session, output), session=identifier,
                    mode=mode, hz=HZ, frame_bytes=HEADER.size + 8 * (model.nq + model.nv + model.na),
                    frames=11400 if benchmark else 3600, duration=190 if benchmark else 60,
                    warmup_seconds=10 if benchmark else 0,
                    loop_start_frame=600 if benchmark else 0,
                    loop_frames=10800 if benchmark else 3600,
                    segments=([dict(name=name, start=10 + i * 60, duration=60)
                               for i, name in enumerate(('base', 'arm', 'combined'))]
                              if benchmark else [dict(name='combined', start=0, duration=60)]),
                    format='<IIQd + float64[nq+nv+na]', generation=0)
    staged_manifest = output / 'manifest.json.tmp'
    staged_manifest.write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    staged_manifest.replace(output / 'manifest.json')
    if not benchmark:
        # Windows releases the portable transfer directory immediately after
        # loading the live viewport. Keep one independent template in WSL
        # before announcing ready; recordings can then hard-link its assets.
        archive = session.output / 'replay-template'
        copy_scene(output, archive, manifest, link=True)
        session.replay_source = (archive, manifest)
    # The generated source XML contains an absolute upstream include; it is not a
    # bundle dependency and must never be copied to the Windows consumer.
    if session_output is None:
        shutil.rmtree(output / 'scene')
    return session, manifest


def offline(session, manifest, output, *, benchmark=False):
    origin = float(session.sim.data.time)
    initial = session.sim.action.copy()
    sequence = 0
    with (output / 'poses.bin').open('xb') as stream:
        def emit(current):
            nonlocal sequence
            stream.write(snapshot(current, manifest['session'], 0, sequence, origin))
            sequence += 1

        for cycle in range(manifest['frames'] // 2):
            session.tick(command=automatic_action(initial, cycle * PERIOD, benchmark), on_snapshot=emit)
    return sequence


def live(session, manifest, stream, *, manual=False, benchmark=False, report_state=False):
    commands = queue.Queue(maxsize=128)
    threading.Thread(target=read_commands, args=(sys.stdin, commands), daemon=True).start()
    origin = float(session.sim.data.time)
    initial = session.sim.action.copy()
    sequence = generation = 0
    next_tick = next_state = time.monotonic()
    frame_deadline = next_tick
    automatic = not manual

    def emit(message):
        sys.stderr.write(json.dumps(message, ensure_ascii=False, allow_nan=False) + '\n')
        sys.stderr.flush()

    session.notify = lambda: emit(dict(type='state', state=session.state(), generation=generation))
    emit(dict(type='ready', manifest=manifest, state=session.state(), generation=generation))
    pending_input = None

    def acknowledge_input(first_sequence=None):
        nonlocal pending_input
        if pending_input and session.input_deadline is None:
            applied = (session.controller == pending_input['owner'] and session.seq == pending_input['seq'])
            emit(dict(type='reply', id=pending_input['id'], ok=applied, state=session.state(),
                      generation=generation, first_sequence=first_sequence if applied else None,
                      error=None if applied else 'Input cancelled'))
            pending_input = None

    def publish(current):
        nonlocal sequence, frame_deadline
        delay = frame_deadline - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        stream.write(snapshot(current, manifest['session'], generation, sequence, origin))
        stream.flush()
        # Acknowledge as soon as the first affected midpoint has been sent.
        acknowledge_input(sequence)
        sequence += 1
        frame_deadline += 1 / HZ

    while session.phase != 'closed':
        for _ in range(32):
            try:
                request, received, error = commands.get_nowait()
            except queue.Empty:
                break
            if error == 'eof':
                session.close('stdin_closed')
                break
            if error:
                emit(dict(type='reply', id=None, ok=False, error=error, generation=generation))
                continue
            try:
                result = session.command(request, received)
                if request['action'] in ('acquire', 'release'):
                    automatic = False
                if (request['action'] in ('reset', 'pause_recording', 'resume_recording')
                        or request['action'] == 'start_recording' and
                        (request.get('reset') is True or request.get('start_id') is not None)):
                    generation += 1
                    origin = float(session.sim.data.time)
                    initial = session.sim.action.copy()
                if request['action'] == 'input' and session.input_deadline is not None:
                    pending_input = request
                else:
                    emit(dict(type='reply', id=request['id'], ok=True, state=session.state(),
                              generation=generation, **result))
            except (ValueError, OSError, RuntimeError) as exc:
                if request.get('action') in ('start_recording', 'stop_recording', 'reset', 'close'):
                    session.error = str(exc)
                emit(dict(type='reply', id=request['id'], ok=False, error=str(exc),
                          state=session.state(), generation=generation))
            if session.phase == 'closed':
                break
        now = time.monotonic()
        if session.phase != 'closed' and now >= next_tick:
            frame_deadline = max(frame_deadline, now)
            elapsed = float(session.sim.data.time) - origin
            action = automatic_action(initial, elapsed, benchmark) if automatic else None
            session.tick(command=action, on_snapshot=publish)
            next_tick = max(next_tick + PERIOD, time.monotonic())
        acknowledge_input()
        if report_state and now >= next_state:
            session.notify()
            next_state = time.monotonic() + .1
        if session.phase != 'closed':
            time.sleep(min(.005, max(0., next_tick - time.monotonic())))
    emit(dict(type='state', state=session.state(), generation=generation))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--session-output', type=Path)
    parser.add_argument('--mode', choices=LIVE_CUBE_SIDES, default='push')
    parser.add_argument('--tool', choices=tool_names(), default='claw')
    parser.add_argument('--tool-spec', help=argparse.SUPPRESS)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--manual', action='store_true')
    parser.add_argument('--benchmark', action='store_true')
    args = parser.parse_args()
    if args.session_output is not None and (not args.live or not args.manual or args.benchmark):
        parser.error('--session-output requires manual live mode')
    if args.tool_spec:
        try:
            spec = decode_tool_spec(args.tool_spec)
        except ValueError as exc:
            parser.error(str(exc))
        if spec.name != args.tool:
            parser.error('--tool and --tool-spec refer to different end effectors')
        args.tool = spec
    binary = sys.stdout.buffer
    session = None
    with redirect_stdout(sys.stderr):
        try:
            session, manifest = prepare(args.output, args.mode, benchmark=args.benchmark,
                                        session_output=args.session_output, tool=args.tool)
            if args.live:
                live(session, manifest, binary, manual=args.manual, benchmark=args.benchmark,
                     report_state=args.session_output is not None)
            else:
                frames = offline(session, manifest, args.output, benchmark=args.benchmark)
                sys.stderr.write(json.dumps(dict(type='complete', frames=frames, manifest=manifest)) + '\n')
        finally:
            if session:
                session.close('source_exit')


if __name__ == '__main__':
    main()
