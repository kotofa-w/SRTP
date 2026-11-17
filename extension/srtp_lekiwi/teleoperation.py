"""WSLg viewer keyboard input, reusing upstream ArmTeleop and key conventions."""
import time
import os
import select
import sys
import termios
import tty

from lekiwi_teleoperate.teleoperate.arm import ArmTeleop

from .simulation import ACTION_NAMES


class TerminalKeyboard:
    """Read keys from the controlling terminal; no global desktop hooks."""
    def __enter__(self):
        if not sys.stdin.isatty():
            raise RuntimeError('Terminal teleop needs an interactive terminal; use a WSL terminal or --input window')
        self.fd = sys.stdin.fileno()
        self.previous = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        return self

    def poll(self, controller):
        while select.select([self.fd], [], [], 0)[0]:
            for key in os.read(self.fd, 64).decode('utf-8', errors='ignore'):
                controller.on_key(ord(key.upper()))

    def __exit__(self, *_):
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.previous)


class KeyboardController:
    def __init__(self, initial_arm=None):
        self.arm = ArmTeleop()
        if initial_arm is not None:
            for name, value in zip(('shoulder_pan', 'shoulder_lift', 'elbow_flex',
                                    'wrist_flex', 'wrist_roll', 'gripper'), initial_arm, strict=True):
                setattr(self.arm, name + '_cmd', float(value))
        self.recent = {}
        self.stopped = False
        self.events = []
        self.speed = .06

    def on_key(self, code):
        if code in (256, ord('Q')):
            self.stopped = True
            return
        if not 0 <= code < 128:
            return
        key = chr(code).lower()
        self.events.append({'key':key, 'wall_monotonic':time.monotonic()})
        if key == ' ':
            self.recent.clear()
        elif key == 'r':
            self.speed = min(.1, self.speed+.02)
        elif key == 'f':
            self.speed = max(.02, self.speed-.02)
        else:
            self.recent[key] = time.monotonic()

    def get_action(self):
        # Viewer callbacks expose presses, so commands expire instead of latching.
        keys = [k for k,t in self.recent.items() if time.monotonic()-t < .2]
        arm = self.arm.from_keyboard_to_arm_action(keys)
        return [arm[k] for k in ACTION_NAMES[:6]] + [
            self.speed*(('w' in keys)-('s' in keys)),
            self.speed*(('a' in keys)-('d' in keys)),
            20.*(('z' in keys)-('x' in keys)),
        ]
