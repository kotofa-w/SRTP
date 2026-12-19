"""One MuJoCo owner, with JSON-lines control over the Windows launcher's pipes."""
import argparse
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import queue
import sys
import tempfile
import threading
import time

import mujoco
import numpy as np

from .data import append_final_frame, check_trajectory_path, save_trajectory
from .manual_routes import build_route, route_key, solved_tool_contact, tool_contact_geoms
from .pushing import prepare_push_scene
from .replay3d import snapshot_pose, write_pose_replay
from .simulation import GRASP_CUBE_SIDE_M, PUSH_CUBE_SIDE_M, Simulation
from .teleoperation import KeyboardController
from .tools import resolve_tool, tool_names


PERIOD = 1 / 30
LEASE_SECONDS = .25
KEYS = frozenset('wasdzxgtyhujikolp;rf ') | {'shift'}
ARM_FIELDS = ('shoulder_pan', 'shoulder_lift', 'elbow_flex',
              'wrist_flex', 'wrist_roll', 'gripper')
BASE_SPEED = .06
YAW_RATE = 26.0
KEYBOARD_ARM_RATE = 42.0
GAMEPAD_ARM_RATE = 72.0
GRASP_START_ARM_DEGREES = (0., 40.46, 12.32, 21.46, 0.)
LIVE_CUBE_SIDES = {'push': PUSH_CUBE_SIDE_M, 'grasp': GRASP_CUBE_SIDE_M}


def valid_axes(values, count):
    return (isinstance(values, list) and len(values) == count
            and all(type(value) in (int, float) and -1.0 <= value <= 1.0 for value in values))


class _NoPreview:
    """No renderer, server, Rerun import or history for a native consumer."""

    def camera_state(self):
        return {}

    def publish(self, sim, frame):
        pass

    def reset_camera(self):
        pass

    def drag(self, sim, *delta):
        pass

    def orbit(self, *delta):
        pass

    def close(self):
        pass


class LiveSession:
    """All simulation, input and capture transitions run on the calling thread."""

    def __init__(self, output, grpc_port=None, trace=False, *, mode='grasp', preview=True, tool='claw'):
        tool = resolve_tool(tool)
        if mode == 'grasp' and not tool.supports_grasp:
            raise ValueError('该末端仅支持推物场景，请选择 --mode push。')
        if preview:
            from .live_view import LiveView

        self.output = Path(output).resolve(strict=True)
        if not self.output.is_dir():
            raise ValueError('Session output must be an existing directory')
        self.mode = mode
        self.input_client = 'web' if preview else 'desktop'
        self.cube_side_m = LIVE_CUBE_SIDES[mode]
        self.sim = Simulation(self.output / 'scene', cube_side_m=self.cube_side_m, tool=tool)
        # Keep existing claw poses and their labels in the original directory.
        self.start_folder = self.output.parent / 'recording-starts' / self.mode
        if tool.name != 'claw':
            self.start_folder /= tool.name
        if tool.needs_profile_hash:
            # Same name with edited geometry/control must not overwrite another tool's starts.
            tool_id = json.dumps(tool.to_dict(), sort_keys=True).encode()
            self.start_folder /= hashlib.sha256(tool_id).hexdigest()[:20]
        self.phase = 'ready'
        self.frame = self.render_frame = self.preview_publications = 0
        self.controller = None
        self.retired_owners = set()
        self.keys = set()
        self.gamepad = None
        self.camera_input = (0.0, 0.0)
        self.seq = -1
        self.last_input = None
        self.input_deadline = None
        self.last_stop = 'startup'
        self.lease_stop_ms = None
        self.capture = None
        self.rows = []
        self.pose_rows = []
        self.replay_source = None
        self.capture_path = None
        self.recording_origin = None
        self.input_events = self.key_events = self.gamepad_events = 0
        self.error = None
        self.notify = None
        self.trace = trace
        self.pending_trace = None
        self.applied_input = None
        self.view = None
        self.manual_route_id = None
        self.manual_route = None
        self.recording_route = None
        self.manual_contact = 'unknown'
        self._manual_tool_geoms = None
        self.reset()
        self.view = LiveView(self.sim, grpc_port) if preview else _NoPreview()
        self.publish()

    def state(self):
        observation = self.sim.get_observation()
        state = {
            'phase': self.phase, 'frame': self.frame,
            'scene_mode': self.mode, 'cube_side_m': self.cube_side_m,
            'tool': self.sim.tool.to_dict(),
            'sim_time': observation['timestamp'],
            'recording_seconds': (max(0., observation['timestamp'] - self.recording_origin)
                                  if self.recording_origin is not None else 0.),
            'controller': self.controller,
            'base_command': self.sim.action[6:].tolist(),
            'base_velocity': observation['state'][12:15].tolist(),
            'arm_degrees': observation['state'][:6].tolist(),
            'last_stop': self.last_stop, 'lease_stop_ms': self.lease_stop_ms,
            'render_frame': self.render_frame,
            'preview_publications': self.preview_publications,
            'capture': self.capture, 'error': self.error,
            'camera': self.view.camera_state(),
        }
        if self.manual_route is not None:
            state['manual_route'] = self.manual_route
            state['manual_contact'] = self.manual_contact
        if self.trace:
            state['applied_input'] = self.applied_input
        return state

    def stop_motion(self, reason):
        if reason == 'lease' and self.last_input is not None:
            self.lease_stop_ms = round(1000 * (time.monotonic() - self.last_input), 2)
        if self.controller:
            self.retired_owners.add(self.controller)
        self.controller = None
        self.keys.clear()
        self.gamepad = None
        self.camera_input = (0.0, 0.0)
        self.pending_trace = None
        self.last_input = None
        self.input_deadline = None
        self.last_stop = reason
        self.sim.send_action([*self.sim.action[:6], 0., 0., 0.])
        self.keyboard = KeyboardController(initial_arm=self.sim.action[:6])
        self.keyboard.speed = BASE_SPEED

    def list_starts(self):
        if self.input_client != 'desktop':
            raise ValueError('仅原生实验台支持录制起点。')
        expected = self.start_signature()
        keys = []
        for path in self.start_folder.glob('*.json'):
            try:
                self._read_start(path.stem, expected)
            except (OSError, ValueError, TypeError, KeyError):
                continue  # Hidden is not deleted: old variants keep their own starts.
            keys.append(path.stem)
        return sorted(keys, reverse=True)

    def start_signature(self):
        model = self.sim.model
        return dict(version=2, mode=self.mode, cube_side_m=self.cube_side_m,
                    tool=self.sim.tool.to_dict(),
                    joints=[model.joint(i).name for i in range(model.njnt)],
                    types=model.jnt_type.tolist())

    @staticmethod
    def start_name(name):
        if not isinstance(name, str) or not name.isprintable() or len(name.strip()) > 32:
            raise ValueError('起点名称最多 32 个字符，不能包含控制字符。')
        return name.strip()

    def start_names(self, keys):
        names = {}
        for key in keys:
            path = self.start_folder / (key + '.name')
            try:
                if path.is_file() and path.resolve() == path:
                    names[key] = self.start_name(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue  # A damaged label must not prevent restoring the pose.
        return names

    def rename_start(self, key, name):
        if self.phase != 'ready':
            raise ValueError('请先结束录制再改名。')
        name = self.start_name(name)
        self.load_start(key)
        folder = self.start_folder
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            staged = Path(temp) / 'name'
            staged.write_text(name, encoding='utf-8')
            staged.replace(folder / (key + '.name'))

    def save_start(self, name=''):
        if self.input_client != 'desktop' or self.phase != 'ready' or self.controller is not None:
            raise ValueError('请先结束录制并释放控制，再保存起点。')
        name = self.start_name(name)
        folder = self.start_folder
        folder.mkdir(parents=True, exist_ok=True)
        if folder.resolve() != folder:
            raise ValueError('录制起点目录无效。')
        # Store positions and actuator targets, never held keys or motion.
        raw = json.dumps(dict(signature=self.start_signature(), qpos=self.sim.data.qpos.tolist(),
                              arm=self.sim.action[:6].tolist()), allow_nan=False).encode()
        stamp = datetime.now(timezone(timedelta(hours=8))).strftime('%Y%m%d-%H%M%S-%f')
        key = stamp + '-' + hashlib.sha256(raw).hexdigest()[:16]
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            staged = Path(temp) / 'start'
            staged.write_bytes(raw)
            label = folder / (key + '.name')
            if name:
                staged_name = Path(temp) / 'name'
                staged_name.write_text(name, encoding='utf-8')
                os.link(staged_name, label)
            try:
                os.link(staged, folder / (key + '.json'))
            except OSError:
                if name:
                    label.unlink(missing_ok=True)
                raise
        return key

    def load_start(self, key):
        if self.input_client != 'desktop':
            raise ValueError('仅原生实验台支持录制起点。')
        return self._read_start(key, self.start_signature())

    def _read_start(self, key, expected):
        if not isinstance(key, str) or not key or any(c in key for c in ('.', '/', chr(92))):
            raise ValueError('该场景没有所选起点，请重新打开仿真。')
        path = self.start_folder / (key + '.json')
        if not path.is_file():
            raise ValueError('该场景没有所选起点，请重新打开仿真。')
        if path.resolve() != path or path.stat().st_size > 65536:
            raise ValueError('录制起点路径或内容无效。')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest()[:16] != key.split('-')[-1]:
            raise ValueError('起点文件校验失败，请重新保存起点。')
        saved = json.loads(raw)
        if not isinstance(saved, dict):
            raise ValueError('录制起点不是有效记录。')
        signature = saved.get('signature')
        if (isinstance(signature, dict) and signature.get('version') == 1
                and self.sim.tool.name == 'claw' and not self.sim.tool.needs_profile_hash):
            # All v1 files used the preserved OEM claw, never an edited profile.
            expected = {**expected, 'version': 1}
            expected.pop('tool')
        if signature != expected:
            raise ValueError('起点与当前场景或关节配置不一致。')
        qpos = np.asarray(saved['qpos'], dtype=float)
        arm = np.asarray(saved['arm'], dtype=float)
        if (qpos.shape != (self.sim.model.nq,) or arm.shape != (6,)
                or not np.isfinite(qpos).all() or not np.isfinite(arm).all()):
            raise ValueError('起点姿态无效。')
        return qpos, arm

    def select_manual_route(self, value, *, start_id=None):
        if self.input_client != 'desktop' or self.phase != 'ready' or self.controller is not None:
            raise ValueError('请先保存录制并释放控制，再更改参考路线。')
        key = route_key(value)
        if key and self.mode != 'push':
            raise ValueError('参考路线仅适用于推物场景。')
        xy = None
        if key is not None and start_id is not None:
            qpos, _ = self.load_start(start_id)
            model = self.sim.model
            adr = model.jnt_qposadr[model.body_jntadr[self.sim.object]]
            xy = qpos[adr:adr+2]
        route = build_route(key, self.sim, object_xy=xy)
        self.manual_route_id = key
        self.manual_route = route
        self.manual_contact = 'unknown'
        self._manual_tool_geoms = tool_contact_geoms(self.sim) if route is not None else None

    def reset(self, start_id=None):
        if self.phase != 'ready':
            raise ValueError('Stop and save the current recording before resetting')
        saved = self.load_start(start_id) if start_id is not None else None
        self.stop_motion('reset')
        mujoco.mj_resetData(self.sim.model, self.sim.data)
        self.sim.action[:] = 0.
        if saved is not None:
            qpos, arm = saved
            self.sim.data.qpos[:] = qpos
            self.sim.send_action([*arm, 0., 0., 0.])
            mujoco.mj_forward(self.sim.model, self.sim.data)
        else:
            pose = self.sim.tool.pose
            if self.mode == 'grasp':
                jaw_open = math.degrees(self.sim.model.jnt_range[self.sim.arm_joint_ids[-1], 1])
                pose = (*GRASP_START_ARM_DEGREES, jaw_open)
            prepare_push_scene(self.sim, pose=pose)
        self.keyboard = KeyboardController(initial_arm=self.sim.action[:6])
        self.keyboard.speed = BASE_SPEED
        self.step_index = 0
        self.manual_route = build_route(self.manual_route_id, self.sim)
        self.manual_contact = 'unknown'
        if self.view is not None:
            self.view.reset_camera()
            self.publish()

    def publish(self):
        self.view.publish(self.sim, self.frame)
        self.render_frame = self.frame
        self.preview_publications += 1

    def observation(self):
        observation = self.sim.get_observation()
        observation['timestamp'] -= self.recording_origin
        return observation

    def _record_sample(self, action):
        rows = len(self.rows)
        append_final_frame(self.rows, self.observation(), action)
        if self.replay_source is not None:
            pose = snapshot_pose(self.sim.data)
            if len(self.rows) == rows:
                self.pose_rows[-1] = pose
            else:
                self.pose_rows.append(pose)

    def start_recording(self, output, *, reset=False, start_id=None):
        if self.phase != 'ready':
            raise ValueError('A recording is already in progress')
        if not isinstance(output, str) or not Path(output).is_absolute():
            raise ValueError('Recording output must be an absolute WSL directory')
        directory = Path(output).resolve(strict=True)
        if not directory.is_dir():
            raise ValueError('Recording output directory does not exist')
        if not directory.is_relative_to(self.output.parent) or directory.is_relative_to(self.output):
            raise ValueError('Recording output must be a separate experiment under the experiment-desk directory')
        capture_path = check_trajectory_path(directory / 'trajectory.npz')
        if reset or start_id is not None:
            self.reset(start_id)
        # Anchor after applying a saved start/reset, never to the pose before reset.
        self.recording_route = build_route(self.manual_route_id, self.sim)
        self.manual_route = self.recording_route
        self.recording_start_id = start_id
        self.capture_path = capture_path
        self.recording_origin = float(self.sim.data.time)
        self.initial_state = self.sim.get_observation()['state'].tolist()
        self.scripted = False
        self.input_events = self.key_events = self.gamepad_events = 0
        self.rows = []
        self.pose_rows = []
        self._record_sample(self.sim.action.copy())
        self.capture = None
        self.error = None
        self.phase = 'recording'

    def stop_recording(self, reason='stop_recording'):
        phase = self.phase
        if phase not in ('recording', 'paused'):
            raise ValueError('No recording is in progress')
        self.stop_motion(reason)
        self.phase = 'saving'
        if self.notify:
            self.notify()
        self._record_sample(self.sim.action.copy())
        try:
            source = ('keyboard-gamepad' if self.key_events else 'gamepad') if self.gamepad_events else 'keyboard'
            if self.scripted:
                source = 'scripted'
            metadata = {
                'scene': self.mode, 'cube_side_m': self.cube_side_m,
                'tool': self.sim.tool.to_dict(),
                **({'recording_start_id': self.recording_start_id} if self.recording_start_id else {}),
                **({'demonstration_route': self.recording_route} if self.recording_route else {}),
                'input': f'{self.input_client}-{source}', 'termination': reason,
                'operator_verified': False, 'input_event_count': self.input_events,
                'key_event_count': self.key_events, 'gamepad_event_count': self.gamepad_events,
                'initial_state': self.initial_state,
                'final_base_velocity': self.sim.get_observation()['state'][12:15].tolist(),
                'control_hz': 30, 'physics_timestep': float(self.sim.model.opt.timestep),
                'scope': 'Input source only; human operation and demonstration quality require review.',
            }
            # Publish the pair together. A failed write leaves the destination
            # empty and allows another save of the same in-memory recording.
            with tempfile.TemporaryDirectory(dir=self.capture_path.parent.parent) as directory:
                staged = Path(directory) / 'capture'
                trajectory = staged / self.capture_path.name
                save_trajectory(trajectory, self.rows, source=source, metadata=metadata)
                if self.replay_source is not None:
                    model, manifest = self.replay_source
                    write_pose_replay(trajectory, self.pose_rows, model, manifest)
                staged.rename(self.capture_path.parent)
        except Exception:
            # Keep rows available for diagnosis; never overwrite a partial product.
            self.phase = phase
            raise
        self.capture = {
            'trajectory': str(self.capture_path),
            'metadata': str(self.capture_path.with_suffix('.json')),
            'frames': len(self.rows), 'seconds': self.rows[-1][0]['timestamp'],
        }
        self.rows = []
        self.pose_rows = []
        self.recording_origin = None
        self.recording_route = None
        self.phase = 'ready'
        self.error = None
        return True

    def validate_owner(self, owner):
        if not isinstance(owner, str) or not 1 <= len(owner) <= 128:
            raise ValueError('A non-empty controller owner is required')
        if owner in self.retired_owners:
            raise ValueError('Acquire control with a new owner after release or lease expiry')
        if self.controller not in (None, owner):
            raise ValueError('Another page already controls this session')

    def acquire(self, owner, received):
        if self.controller is None:
            self.controller, self.seq = owner, -1
            self.last_input = received
            self.keys.clear()

    def command(self, request, received):
        if self.phase == 'closed':
            raise ValueError('Session is closed')
        action = request.get('action')
        owner = request.get('owner')
        if action == 'acquire':
            if self.phase == 'paused':
                raise ValueError('Resume recording before acquiring control')
            self.validate_owner(owner)
            self.acquire(owner, received)
        elif action in ('heartbeat', 'input'):
            if not owner or owner != self.controller:
                raise ValueError('Acquire control before sending input')
            if (time.monotonic() - received > LEASE_SECONDS
                    or received - self.last_input > LEASE_SECONDS):
                self.stop_motion('lease')
                raise ValueError('Input arrived too late; acquire control again')
            if action == 'heartbeat':
                self.last_input = received
                return {}
            remaining = request.get('remaining_ms')
            if type(remaining) is not int or not 1 <= remaining <= 150:
                raise ValueError('Input must have a valid deadline')
            deadline = received + remaining / 1000
            if time.monotonic() >= deadline:
                self.stop_motion('expired_input')
                raise ValueError('Input expired; acquire control again')
            if self.input_deadline is not None:
                raise ValueError('Wait for the preceding input to take effect')
            seq, keys = request.get('seq'), request.get('keys')
            if type(seq) is not int or seq < 0 or seq <= self.seq:
                raise ValueError('Input sequence must increase')
            if (not isinstance(keys, list) or len(keys) > len(KEYS)
                    or any(not isinstance(key, str) or key.lower() not in KEYS for key in keys)):
                raise ValueError('Input must be a list of supported keyboard keys')
            keys = {key.lower() for key in keys}
            gamepad = request.get('gamepad')
            if gamepad is not None and (keys or not valid_axes(gamepad, 9)):
                raise ValueError('Invalid gamepad axes or simultaneous keyboard input')
            camera = request.get('camera')
            if camera is not None and not valid_axes(camera, 2):
                raise ValueError('Invalid camera axes')
            drag = request.get('drag')
            if drag is not None and (gamepad is not None or not valid_axes(drag, 2)):
                raise ValueError('Invalid mouse drag')
            if self.trace and (keys != self.keys or gamepad != self.gamepad):
                self.pending_trace = (seq, sorted(keys), received)
            self.seq, self.input_deadline = seq, deadline
            self.input_events += 1
            self.key_events += len(keys - self.keys - {'shift'})
            if gamepad and any(gamepad) and gamepad != self.gamepad:
                self.gamepad_events += 1
            if ' ' in keys:
                self.stop_motion('space')
            else:
                # Speed is an edge action; arm and movement keys are held states.
                for key in (keys - self.keys) & {'r', 'f'}:
                    self.keyboard.on_key(ord(key.upper()))
                self.keys = keys
                self.gamepad = gamepad
                if drag is not None:
                    self.view.drag(self.sim, *drag)
                self.camera_input = tuple(camera) if camera is not None else (0.0, 0.0)
        elif action == 'release':
            if self.controller is not None and owner != self.controller:
                raise ValueError('Controller owner does not match')
            if self.controller is not None:
                self.stop_motion('focus')
        elif action == 'list_starts':
            keys = self.list_starts()
            return {'starts': keys, 'names': self.start_names(keys)}
        elif action == 'save_start':
            return {'start_id': self.save_start(request.get('name', ''))}
        elif action == 'rename_start':
            key = request.get('start_id')
            self.rename_start(key, request.get('name'))
            return {'start_id': key}
        elif action == 'select_manual_route':
            self.select_manual_route(request.get('route_id'), start_id=request.get('start_id'))
        elif action == 'reset':
            self.reset(request.get('start_id'))
        elif action == 'start_recording':
            if request.get('take_control') and self.controller not in (None, owner):
                raise ValueError('Another page already controls this session')
            # Web acquires separately after the viewer catches up. Native sends
            # a fresh owner with the recording request. Validate before capture.
            acquire = self.input_client == 'desktop' and request.get('take_control')
            reset = request.get('reset') is True or request.get('start_id') is not None
            if acquire:
                self.validate_owner(owner)
                if reset and self.controller is not None:
                    raise ValueError('Release control and use a new owner before resetting')
            self.start_recording(request.get('output'), reset=reset, start_id=request.get('start_id'))
            if acquire:
                self.acquire(owner, received)
        elif action == 'pause_recording':
            if self.phase not in ('recording', 'paused'):
                raise ValueError('No recording is in progress')
            if self.controller not in (None, owner):
                raise ValueError('Another page already controls this session')
            if self.phase == 'recording':
                self.stop_motion('pause_recording')
                self.phase = 'paused'
                if self.render_frame < self.frame:
                    self.publish()
        elif action == 'resume_recording':
            if self.phase not in ('paused', 'recording'):
                raise ValueError('No recording is in progress')
            self.phase = 'recording'
        elif action == 'stop_recording':
            return {'capture_saved': self.stop_recording()}
        elif action == 'close':
            saved = self.close('closed')
            return {'capture_saved': saved}
        else:
            raise ValueError('Unknown live-session action')
        return {}

    def tick(self, *, command=None, on_snapshot=None):
        if self.phase == 'paused':
            return
        scripted = command is not None
        now = time.monotonic()
        if self.controller and now - self.last_input > LEASE_SECONDS:
            self.stop_motion('lease')
        if self.input_deadline is not None and now >= self.input_deadline:
            self.stop_motion('expired_input')
        self.input_deadline = None
        self.keyboard.recent = {key: now for key in self.keys - {'r', 'f', 'shift'}}
        if command is None and self.gamepad is None:
            command = self.keyboard.get_action()
            # Upstream adds one degree per tick. Scale the increment, never the pose.
            fine = .33 if 'shift' in self.keys else 1.
            for i, current in enumerate(self.sim.action[:6]):
                command[i] = current + (command[i] - current) * KEYBOARD_ARM_RATE * PERIOD * fine
            command[6] *= fine
            command[7] *= fine
            command[8] = YAW_RATE * fine * (('z' in self.keys) - ('x' in self.keys))
            if command[6] and command[7]:
                command[6] /= 2 ** .5
                command[7] /= 2 ** .5
        elif command is None:
            *arm, forward, left, yaw = self.gamepad
            command = [
                current + rate * GAMEPAD_ARM_RATE * PERIOD
                for current, rate in zip(self.sim.action[:6], arm, strict=True)
            ] + [self.keyboard.speed * forward, self.keyboard.speed * left, YAW_RATE * yaw]
        action = self.sim.send_action(command)
        # Reflect actuator clipping in the incremental arm controller too.
        for name, value in zip(ARM_FIELDS, action[:6], strict=True):
            setattr(self.keyboard.arm, name + '_cmd', float(value))
        if self.phase == 'recording':
            self.scripted |= scripted
            self._record_sample(action)
        # 33/33/34 one-millisecond steps preserve the existing 30-fps export contract.
        before = round(self.step_index / 30 / self.sim.model.opt.timestep)
        self.step_index += 1
        after = round(self.step_index / 30 / self.sim.model.opt.timestep)
        if on_snapshot is None:
            self.sim.step((after - before) * self.sim.model.opt.timestep)
        else:
            # Same cumulative millisecond boundaries and held action as V28.
            middle = round((self.step_index - .5) / 30 / self.sim.model.opt.timestep)
            self.sim.step((middle - before) * self.sim.model.opt.timestep)
            on_snapshot(self)
            self.sim.step((after - middle) * self.sim.model.opt.timestep)
            on_snapshot(self)
        if self._manual_tool_geoms is not None:
            self.manual_contact = solved_tool_contact(self.sim, self._manual_tool_geoms)
        if any(self.camera_input):
            self.view.orbit(*self.camera_input, PERIOD)
        self.frame += 1
        stepped_at = time.monotonic() if self.pending_trace else None
        self.publish()
        if self.pending_trace:
            seq, keys, received = self.pending_trace
            self.pending_trace = None
            self.applied_input = dict(seq=seq, keys=keys, frame=self.frame,
                                      pipe_to_step_ms=(stepped_at - received) * 1000,
                                      base_command=action[6:].tolist())
            self.notify()

    def close(self, reason):
        if self.phase == 'closed':
            return False
        self.stop_motion(reason)
        try:
            saved = self.stop_recording(reason) if self.phase in ('recording', 'paused') else False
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
    parser.add_argument('--mode', choices=LIVE_CUBE_SIDES, default='grasp')
    parser.add_argument('--tool', choices=tool_names(), default='claw')
    parser.add_argument('--trace', action='store_true')
    parser.add_argument('--preview-batch-ms', type=int, choices=(10, 200))
    args = parser.parse_args()
    if not 1 <= args.grpc_port <= 65535:
        parser.error('--grpc-port must be between 1 and 65535')
    if args.preview_batch_ms is not None:
        os.environ['RERUN_FLUSH_TICK_SECS'] = str(args.preview_batch_ms / 1000)
    protocol = sys.stdout

    def emit(message):
        protocol.write(json.dumps(message, ensure_ascii=False, allow_nan=False) + '\n')
        protocol.flush()

    session = None
    # Library diagnostics belong on stderr, leaving stdout a strict JSON-lines pipe.
    with redirect_stdout(sys.stderr):
        try:
            session = LiveSession(args.output, args.grpc_port, args.trace, mode=args.mode, tool=args.tool)
            session.notify = lambda: emit({'type': 'state', 'state': session.state()})
            emit({'type': 'ready', 'state': session.state(), 'viewer_uri': session.view.uri})
            commands = queue.Queue(maxsize=128)
            threading.Thread(target=read_commands, args=(sys.stdin, commands), daemon=True).start()
            next_tick = next_state = time.monotonic()
            pending_input = None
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
                        if request['action'] == 'input' and session.input_deadline is not None:
                            pending_input = request
                        else:
                            emit({'type': 'reply', 'id': request['id'], 'ok': True,
                                  'state': session.state(), **result})
                    except (ValueError, OSError, RuntimeError) as exc:
                        if request.get('action') not in ('acquire', 'input', 'heartbeat', 'release',
                                                        'pause_recording', 'resume_recording'):
                            session.error = str(exc)
                        emit({'type': 'reply', 'id': request['id'], 'ok': False,
                              'state': session.state(), 'error': str(exc)})
                    if session.phase == 'closed':
                        break
                now = time.monotonic()
                if session.phase != 'closed' and now >= next_tick:
                    session.tick()
                    next_tick = max(next_tick + PERIOD, time.monotonic())
                if pending_input and session.input_deadline is None:
                    applied = (session.controller == pending_input['owner']
                               and session.seq == pending_input['seq'])
                    emit({'type': 'reply', 'id': pending_input['id'], 'ok': applied,
                          'state': session.state(), 'error': None if applied else 'Input cancelled'})
                    pending_input = None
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
