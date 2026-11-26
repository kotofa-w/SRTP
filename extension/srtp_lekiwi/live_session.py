"""One MuJoCo owner, with JSON-lines control over the Windows launcher's pipes."""
import argparse
from contextlib import redirect_stdout
import json
from pathlib import Path
import queue
import sys
import threading
import time

import mujoco

from .data import append_final_frame, check_trajectory_path, save_trajectory
from .pushing import prepare_push_scene
from .simulation import Simulation
from .teleoperation import KeyboardController


PERIOD = 1 / 30
LEASE_SECONDS = .25
KEYS = frozenset('wasdzxgtyhujikolp;rf ')
ARM_FIELDS = ('shoulder_pan', 'shoulder_lift', 'elbow_flex',
              'wrist_flex', 'wrist_roll', 'gripper')


class LiveSession:
    """All simulation, input and capture transitions run on the calling thread."""

    def __init__(self, output, grpc_port):
        from .live_view import LiveView

        self.output = Path(output).resolve(strict=True)
        if not self.output.is_dir():
            raise ValueError('Session output must be an existing directory')
        self.sim = Simulation(self.output / 'scene')
        self.phase = 'ready'
        self.frame = self.render_frame = 0
        self.controller = None
        self.retired_owners = set()
        self.keys = set()
        self.seq = -1
        self.last_input = None
        self.last_stop = 'startup'
        self.lease_stop_ms = None
        self.capture = None
        self.rows = []
        self.capture_path = None
        self.recording_origin = None
        self.input_events = self.key_events = 0
        self.error = None
        self.notify = None
        self.reset()
        self.view = LiveView(self.sim, grpc_port)
        self.publish()

    def state(self):
        observation = self.sim.get_observation()
        return {
            'phase': self.phase, 'frame': self.frame,
            'sim_time': observation['timestamp'],
            'recording_seconds': (max(0., observation['timestamp'] - self.recording_origin)
                                  if self.recording_origin is not None else 0.),
            'controller': self.controller,
            'base_command': self.sim.action[6:].tolist(),
            'base_velocity': observation['state'][12:15].tolist(),
            'arm_degrees': observation['state'][:6].tolist(),
            'last_stop': self.last_stop, 'lease_stop_ms': self.lease_stop_ms,
            'render_frame': self.render_frame,
            'capture': self.capture, 'error': self.error,
        }

    def stop_motion(self, reason):
        if reason == 'lease' and self.last_input is not None:
            self.lease_stop_ms = round(1000 * (time.monotonic() - self.last_input), 2)
        if self.controller:
            self.retired_owners.add(self.controller)
        self.controller = None
        self.keys.clear()
        self.last_input = None
        self.last_stop = reason
        self.sim.send_action([*self.sim.action[:6], 0., 0., 0.])
        self.keyboard = KeyboardController(initial_arm=self.sim.action[:6])
        self.keyboard.speed = .04

    def reset(self):
        if self.phase != 'ready':
            raise ValueError('Stop and save the current recording before resetting')
        self.stop_motion('reset')
        mujoco.mj_resetData(self.sim.model, self.sim.data)
        self.sim.action[:] = 0.
        prepare_push_scene(self.sim)
        self.keyboard = KeyboardController(initial_arm=self.sim.action[:6])
        self.keyboard.speed = .04
        self.step_index = 0

    def publish(self):
        self.view.publish(self.sim, self.frame)
        self.render_frame = self.frame

    def observation(self):
        observation = self.sim.get_observation()
        observation['timestamp'] -= self.recording_origin
        return observation

    def start_recording(self, output):
        if self.phase != 'ready':
            raise ValueError('A recording is already in progress')
        if not isinstance(output, str) or not Path(output).is_absolute():
            raise ValueError('Recording output must be an absolute WSL directory')
        directory = Path(output).resolve(strict=True)
        if not directory.is_dir():
            raise ValueError('Recording output directory does not exist')
        if not directory.is_relative_to(self.output.parent) or directory.is_relative_to(self.output):
            raise ValueError('Recording output must be a separate experiment under the experiment-desk directory')
        self.capture_path = check_trajectory_path(directory / 'trajectory.npz')
        self.recording_origin = float(self.sim.data.time)
        self.initial_state = self.sim.get_observation()['state'].tolist()
        self.input_events = self.key_events = 0
        self.rows = [(self.observation(), self.sim.action.copy())]
        self.capture = None
        self.error = None
        self.phase = 'recording'

    def stop_recording(self, reason='stop_recording'):
        if self.phase != 'recording':
            raise ValueError('No recording is in progress')
        self.stop_motion(reason)
        self.phase = 'saving'
        if self.notify:
            self.notify()
        append_final_frame(self.rows, self.observation(), self.sim.action.copy())
        try:
            save_trajectory(self.capture_path, self.rows, source='keyboard', metadata={
                'scene': 'push', 'input': 'web-keyboard', 'termination': reason,
                'operator_verified': False, 'input_event_count': self.input_events,
                'key_event_count': self.key_events, 'initial_state': self.initial_state,
                'final_base_velocity': self.sim.get_observation()['state'][12:15].tolist(),
                'control_hz': 30, 'physics_timestep': float(self.sim.model.opt.timestep),
                'scope': 'Input source only; human operation and demonstration quality require review.',
            })
        except Exception:
            # Keep rows available for diagnosis; never overwrite a partial product.
            self.phase = 'recording'
            raise
        self.capture = {
            'trajectory': str(self.capture_path),
            'metadata': str(self.capture_path.with_suffix('.json')),
            'frames': len(self.rows), 'seconds': self.rows[-1][0]['timestamp'],
        }
        self.rows = []
        self.recording_origin = None
        self.phase = 'ready'
        return True

    def command(self, request, received):
        if self.phase == 'closed':
            raise ValueError('Session is closed')
        action = request.get('action')
        owner = request.get('owner')
        if action == 'acquire':
            if not isinstance(owner, str) or not 1 <= len(owner) <= 128:
                raise ValueError('A non-empty controller owner is required')
            if owner in self.retired_owners:
                raise ValueError('Acquire control with a new owner after release or lease expiry')
            if self.controller not in (None, owner):
                raise ValueError('Another page already controls this session')
            if self.controller is None:
                self.controller, self.seq = owner, -1
                self.last_input = received
                self.keys.clear()
        elif action == 'input':
            if not owner or owner != self.controller:
                raise ValueError('Acquire control before sending input')
            seq, keys = request.get('seq'), request.get('keys')
            if type(seq) is not int or seq < 0 or seq <= self.seq:
                raise ValueError('Input sequence must increase')
            if (not isinstance(keys, list) or len(keys) > len(KEYS)
                    or any(not isinstance(key, str) or key.lower() not in KEYS for key in keys)):
                raise ValueError('Input must be a list of supported keyboard keys')
            if (time.monotonic() - received > LEASE_SECONDS
                    or received - self.last_input > LEASE_SECONDS):
                self.stop_motion('lease')
                raise ValueError('Input arrived too late; acquire control again')
            keys = {key.lower() for key in keys}
            self.seq, self.last_input = seq, received
            self.input_events += 1
            self.key_events += len(keys - self.keys)
            if ' ' in keys:
                self.stop_motion('space')
            else:
                # Speed is an edge action; arm and movement keys are held states.
                for key in (keys - self.keys) & {'r', 'f'}:
                    self.keyboard.on_key(ord(key.upper()))
                self.keys = keys
        elif action == 'release':
            if self.controller is not None and owner != self.controller:
                raise ValueError('Controller owner does not match')
            if self.controller is not None:
                self.stop_motion('focus')
        elif action == 'reset':
            self.reset()
            self.publish()
        elif action == 'start_recording':
            self.start_recording(request.get('output'))
        elif action == 'stop_recording':
            return {'capture_saved': self.stop_recording()}
        elif action == 'close':
            saved = self.close('closed')
            return {'capture_saved': saved}
        else:
            raise ValueError('Unknown live-session action')
        return {}

    def tick(self):
        now = time.monotonic()
        if self.controller and now - self.last_input > LEASE_SECONDS:
            self.stop_motion('lease')
        self.keyboard.recent = {key: now for key in self.keys - {'r', 'f'}}
        action = self.sim.send_action(self.keyboard.get_action())
        # Reflect actuator clipping in the incremental arm controller too.
        for name, value in zip(ARM_FIELDS, action[:6], strict=True):
            setattr(self.keyboard.arm, name + '_cmd', float(value))
        if self.phase == 'recording':
            append_final_frame(self.rows, self.observation(), action)
        # 33/33/34 one-millisecond steps preserve the existing 30-fps export contract.
        before = round(self.step_index / 30 / self.sim.model.opt.timestep)
        self.step_index += 1
        after = round(self.step_index / 30 / self.sim.model.opt.timestep)
        self.sim.step((after - before) * self.sim.model.opt.timestep)
        self.frame += 1
        if self.frame % 2 == 0:
            self.publish()

    def close(self, reason):
        if self.phase == 'closed':
            return False
        self.stop_motion(reason)
        try:
            saved = self.stop_recording(reason) if self.phase == 'recording' else False
        finally:
            try:
                self.view.close()
            finally:
                self.phase = 'closed'
        return saved


def read_commands(stream, commands):
    """The reader owns no MuJoCo data and never writes protocol output."""
    try:
        for line in stream:
            received = time.monotonic()
            try:
                if len(line) > 8192:
                    raise ValueError('Command exceeds 8192 characters')
                request = json.loads(line)
                if (not isinstance(request, dict) or not isinstance(request.get('id'), str)
                        or not 1 <= len(request['id']) <= 128):
                    raise ValueError('Command must have a non-empty string id')
                commands.put((request, received, None))
            except (ValueError, TypeError) as exc:
                commands.put((None, received, str(exc)))
    finally:
        commands.put((None, time.monotonic(), 'eof'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--grpc-port', type=int, required=True)
    args = parser.parse_args()
    if not 1 <= args.grpc_port <= 65535:
        parser.error('--grpc-port must be between 1 and 65535')
    protocol = sys.stdout

    def emit(message):
        protocol.write(json.dumps(message, ensure_ascii=False, allow_nan=False) + '\n')
        protocol.flush()

    session = None
    # Library diagnostics belong on stderr, leaving stdout a strict JSON-lines pipe.
    with redirect_stdout(sys.stderr):
        try:
            session = LiveSession(args.output, args.grpc_port)
            session.notify = lambda: emit({'type': 'state', 'state': session.state()})
            emit({'type': 'ready', 'state': session.state(), 'viewer_uri': session.view.uri})
            commands = queue.Queue(maxsize=128)
            threading.Thread(target=read_commands, args=(sys.stdin, commands), daemon=True).start()
            next_tick = next_state = time.monotonic()
            while session.phase != 'closed':
                # Bound command work per iteration so input floods cannot stop physics/watchdogs.
                for _ in range(32):
                    try:
                        request, received, error = commands.get_nowait()
                    except queue.Empty:
                        break
                    if error == 'eof':
                        session.close('stdin_closed')
                        break
                    if error:
                        emit({'type': 'reply', 'id': None, 'ok': False,
                              'state': session.state(), 'error': error})
                        continue
                    try:
                        result = session.command(request, received)
                        emit({'type': 'reply', 'id': request['id'], 'ok': True,
                              'state': session.state(), **result})
                    except (ValueError, OSError, RuntimeError) as exc:
                        session.error = str(exc)
                        emit({'type': 'reply', 'id': request['id'], 'ok': False,
                              'state': session.state(), 'error': str(exc)})
                    if session.phase == 'closed':
                        break
                now = time.monotonic()
                if session.phase != 'closed' and now >= next_tick:
                    session.tick()
                    next_tick = max(next_tick + PERIOD, time.monotonic())
                if now >= next_state or session.phase == 'closed':
                    emit({'type': 'state', 'state': session.state()})
                    next_state = time.monotonic() + .1
                if session.phase != 'closed':
                    time.sleep(min(.005, max(0., next_tick - time.monotonic())))
        except (KeyboardInterrupt, Exception) as exc:
            if session:
                session.error = str(exc) or type(exc).__name__
                session.close('keyboard_interrupt' if isinstance(exc, KeyboardInterrupt) else 'error')
                emit({'type': 'state', 'state': session.state()})
            raise


if __name__ == '__main__':
    main()
