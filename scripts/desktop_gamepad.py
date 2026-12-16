"""Windows XInput polling with the experiment desk's motion and camera axes."""

import ctypes
import math
import sys
import time


class _State(ctypes.Structure):
    # XINPUT_STATE followed inline by its XINPUT_GAMEPAD fields.
    _fields_ = [
        ("packet", ctypes.c_uint32),
        ("buttons", ctypes.c_uint16),
        ("lt", ctypes.c_uint8), ("rt", ctypes.c_uint8),
        ("lx", ctypes.c_int16), ("ly", ctypes.c_int16),
        ("rx", ctypes.c_int16), ("ry", ctypes.c_int16),
    ]


_UP, _DOWN, _LEFT, _RIGHT = 1, 2, 4, 8
_LB, _RB = 0x100, 0x200
_A, _B, _X, _Y = 0x1000, 0x2000, 0x4000, 0x8000


def _load_xinput():
    if sys.platform == "win32":
        for dll in ("xinput1_4.dll", "xinput9_1_0.dll"):
            try:
                read = ctypes.WinDLL(dll, winmode=0x800).XInputGetState
            except (OSError, AttributeError):
                continue
            read.argtypes = (ctypes.c_uint32, ctypes.POINTER(_State))
            read.restype = ctypes.c_uint32
            return read
    return None


def _stick(x, y, threshold):
    x = x / (32768 if x < 0 else 32767)
    y = y / (32768 if y < 0 else 32767)
    radius = math.hypot(x, y)
    if radius <= threshold:
        return 0, 0
    scale = (min(radius, 1) - threshold) / ((1 - threshold) * radius)
    return x * scale, y * scale


class Gamepad:
    def __init__(self):
        self._read = _load_xinput()
        self._slot = None
        self._next_scan = 0
        self._reset()

    def _reset(self):
        self._ready = self._centered = self._camera_ready = False
        self._mode = None
        self._camera = [0, 0]

    def poll(self, armed: bool):
        """Return optional nine-axis command, camera [right, up], status and release."""
        if self._read is None:
            return None, [0, 0], "XInput 不可用", False
        state = _State()
        if self._slot is None:
            # Avoid repeatedly probing four empty slots on the render thread.
            if time.monotonic() >= self._next_scan:
                self._next_scan = time.monotonic() + 0.5
                for slot in range(4):
                    if self._read(slot, ctypes.byref(state)) == 0:
                        self._slot = slot
                        break
            if self._slot is None:
                return None, [0, 0], "未连接 Xbox 手柄", False
        elif self._read(self._slot, ctypes.byref(state)) != 0:
            self._slot = None
            release = armed and (self._mode is not None or any(self._camera))
            self._reset()
            return None, [0, 0], "手柄已断开", release

        buttons = state.buttons
        if not armed or buttons & _B:
            self._reset()
            return None, [0, 0], "B 已撤控" if armed else "手柄已连接", armed

        # XInput already uses positive Y for stick-up, unlike the browser API.
        rx, ry = _stick(state.rx, state.ry, 0.265)
        if not rx and not ry:
            self._camera_ready = True
        if self._camera_ready:
            self._camera = [round(rx, 2), round(ry, 2)]

        lx, ly = _stick(state.lx, state.ly, 0.24)
        lt = max(0, (state.lt / 255 - 0.118) / 0.882)
        rt = max(0, (state.rt / 255 - 0.118) / 0.882)
        pitch = bool(buttons & _DOWN) - bool(buttons & _UP)
        turn = bool(buttons & _LEFT) - bool(buttons & _RIGHT)
        elbow = bool(buttons & _A) - bool(buttons & _Y)
        centered = not any((lx, ly, lt, rt, pitch, turn, elbow))
        if not buttons & _LB:
            self._ready = centered
            self._mode = None
            status = "右杆视角 · LB 使能 · X 微调" if centered else "请先回中再按 LB"
            return None, self._camera, status, False
        if not self._ready:
            return None, self._camera, "请松开 LB 并回中", False

        mode = "机械臂" if buttons & _RB else "底盘"
        if mode != self._mode:
            self._centered = self._mode is None or centered
            self._mode = mode
        if not self._centered and not centered:
            return [0] * 9, self._camera, "切换后请先回中", False
        self._centered = True
        if buttons & _RB:
            command = [-lx, -ly, elbow, pitch, -turn, rt - lt, 0, 0, 0]
        else:
            command = [0, 0, 0, 0, 0, 0, ly, -lx, turn]
        fine = buttons & _X
        axes = [round(value * (0.33 if fine else 1), 2) for value in command]
        return axes, self._camera, mode + (" · 微调" if fine else " · LB 使能"), False
