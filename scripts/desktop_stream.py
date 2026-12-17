"""Windows-side loader for locally generated MuJoCo assets and pose streams."""
from pathlib import Path
import hashlib
from io import TextIOBase
import json
import os
import struct
import subprocess
import sys
import threading
import time

import mujoco as mj
import numpy as np

HEADER = struct.Struct('<IIQd')
ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'work' / 'desktop'


def mounted(path, launcher):
    """Resolve the selected distro's real mount root instead of assuming /mnt."""
    value = subprocess.check_output(
        [*launcher, 'wslpath', '-a', path.as_posix()],
        encoding='utf-8', timeout=20, creationflags=subprocess.CREATE_NO_WINDOW,
    ).strip()
    if not value.startswith('/'):
        raise RuntimeError('Cannot resolve the Windows path inside the selected WSL distribution.')
    return value


def start_source(directory, args, *, wsl=None, project=None, session_output=None):
    script = ('repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"; export PYTHONPATH="$1/extension:$repo/packages/lekiwi_teleoperate"; '
              'shift; exec "$repo/.venv/bin/python" -Bu -m srtp_lekiwi.desktop_source "$@"')
    launcher = wsl or ['wsl.exe', '-d', os.environ.get('SRTP_WSL_DISTRO') or 'Ubuntu-24.04', '--exec']
    cmd = [*launcher, 'bash', '-c', script, 'desktop',
           project or mounted(ROOT, launcher), '--output', mounted(directory, launcher), '--mode', args.mode,
           '--tool', getattr(args, 'tool', 'claw')]
    if profile := getattr(args, 'tool_spec', None):
        cmd.extend(['--tool-spec', profile])
    if session_output is not None:
        cmd.extend(['--session-output', session_output])
    if args.benchmark:
        cmd.append('--benchmark')
    if not args.live:
        result = subprocess.run(cmd, creationflags=subprocess.CREATE_NO_WINDOW, stderr=subprocess.PIPE)
        if result.returncode:
            print(result.stderr.decode(errors='replace'), file=sys.stderr)
            result.check_returncode()
        return None
    cmd.append('--live')
    if args.input_test or session_output is not None:
        cmd.append('--manual')
    return subprocess.Popen(cmd, creationflags=subprocess.CREATE_NO_WINDOW, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE)


class Source:
    def __init__(self, directory, process, *, on_message=None):
        self.process = process
        self.on_message = on_message
        self.latest = self.error = None
        self.received = None
        self.first_received = None
        self.stream_hz = None
        self.max_receive_gap = 0
        self.acks = []
        self.generation = 0
        self.ready = threading.Event()
        manifest = directory / 'manifest.json'
        if process:
            self.reply_thread = threading.Thread(target=self.replies, daemon=True)
            self.reply_thread.start()
            deadline = time.monotonic() + 45
            while not manifest.exists():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError('WSL 未就绪，请检查上方错误')
                time.sleep(.02)
        info = json.loads(manifest.read_bytes())
        if info['version'] != mj.__version__ or 'scene.xml' not in info['files']:
            raise ValueError('MuJoCo 版本或场景不匹配')
        for name, digest in info['files'].items():
            asset = (directory / name).resolve()
            if not asset.is_relative_to(directory) or hashlib.sha256(asset.read_bytes()).hexdigest() != digest:
                raise ValueError(f'资源校验失败 {name}')
        m = self.model = mj.MjModel.from_xml_path(str(directory / 'scene.xml'))
        self.size = HEADER.size + 8 * (m.nq + m.nv + m.na)
        if ([m.joint(i).name or None for i in range(m.njnt)] != info['joints']
                or [m.nq, m.nv, m.na] != [info[k] for k in ('nq', 'nv', 'na')]
                or self.size != info['frame_bytes']):
            raise ValueError('关节或姿态格式不匹配')
        self.info = info
        if process:
            if not self.ready.wait(5) or self.remote_manifest != info:
                raise ValueError('WSL 会话与本地模型清单不一致')
            self.pose_thread = threading.Thread(target=self.read, daemon=True)
            self.pose_thread.start()
        else:
            self.poses = (directory / 'poses.bin').read_bytes()
            if len(self.poses) != info['frames'] * self.size:
                raise ValueError('姿态序列不完整')

    def replies(self):
        try:
            for raw in self.process.stderr:
                received = time.perf_counter()
                try:
                    message = json.loads(raw.lstrip(b'\0'))
                except (ValueError, UnicodeError):
                    if b'\0' not in raw:
                        print(raw.decode(errors='replace'), file=sys.stderr, end='')
                    continue
                if not isinstance(message, dict) or message.get('type') not in ('ready', 'state', 'reply'):
                    continue
                self.generation = max(self.generation, message.get('generation', 0))
                if self.on_message:
                    self.on_message(message)
                elif message['type'] == 'reply':
                    # Only finite benchmark runs need the complete input history.
                    self.acks.append((received, message))
                if message['type'] == 'ready':
                    self.remote_manifest = message['manifest']
                    self.ready.set()
        finally:
            if self.on_message:
                self.on_message(None)

    def send(self, action, **kw):
        message = json.dumps(dict(action=action, **kw)) + '\n'
        stream = self.process.stdin
        stream.write(message if isinstance(stream, TextIOBase) else message.encode())
        stream.flush()

    def unpack(self, raw):
        session, generation, seq, stamp = HEADER.unpack_from(raw)
        if session != self.info['session']:
            raise ValueError('会话不匹配')
        return generation, seq, stamp, np.frombuffer(raw, '<f8', offset=HEADER.size)

    def read(self):
        try:
            while True:
                raw = self.process.stdout.read(self.size)
                if len(raw) != self.size:
                    raise EOFError('WSL 姿态流中断')
                frame = self.unpack(raw)
                if self.latest is None or frame[:2] > self.latest[:2]:
                    now = time.perf_counter()
                    if self.latest is None or frame[0] != self.latest[0]:
                        self.first_received = now, frame[1]
                        self.max_receive_gap = 0
                    elif now > self.first_received[0]:
                        start, first = self.first_received
                        self.stream_hz = (frame[1] - first) / (now - start)
                        self.max_receive_gap = max(self.max_receive_gap, now - self.received)
                    self.received = now
                    self.latest = frame
        except Exception as exc:
            self.latest = None
            self.error = str(exc)

    def sample(self, elapsed):
        if self.process:
            frame = self.latest
            return frame if frame and frame[0] >= self.generation else None
        seq = int(elapsed * 60)
        start = self.info.get('loop_start_frame', 0)
        index = seq if seq < start else start + (seq - start) % (self.info['frames'] - start)
        offset = index * self.size
        _, original, stamp, pose = self.unpack(self.poses[offset:offset + self.size])
        if original != index:
            raise ValueError('离线帧顺序错误')
        return 0, seq, stamp, pose
