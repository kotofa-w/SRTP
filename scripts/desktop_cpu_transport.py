"""Small bounded request/response protocol for the Windows workbench's WSL CPU renderer."""
import json
import os
from pathlib import Path
import shutil
import struct
import sys

SIZE = (640, 410)
HEADER = struct.Struct('<4sII')
MAGIC = b'SRTP'
MAX_JPEG = 1024**2
MAX_GREETING = 4096
WSL_STARTUP_LIMIT_MS = 8000
FRAME_LIMIT_MS = 2000
# Convert inside the worker's selected distro, under the QProcess timeout.
# $1 and $2 stay positional and are never interpolated into shell instructions.
_LAUNCH = ('set -e; repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"; '
           'worker=$(wslpath -a "$1"); model=$(wslpath -a "$2"); '
           'exec env MUJOCO_GL=egl PYOPENGL_PLATFORM=egl GALLIUM_DRIVER=llvmpipe '
           'LIBGL_ALWAYS_SOFTWARE=1 LP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 '
           '"$repo/.venv/bin/python" -Bu "$worker" "$model"')


def cpu_available():
    """Only the platform/launcher is detectable until WSL renders a real frame."""
    return sys.platform == 'win32' and bool(shutil.which('wsl.exe'))


def renderer_command(model_path):
    # Use the same distro override as the public simulation launcher.
    distro = os.environ.get('SRTP_WSL_DISTRO') or 'Ubuntu-24.04'
    worker = Path(__file__).resolve().with_name('desktop_cpu_renderer.py')
    model = Path(model_path).resolve()
    return ('wsl.exe', ['-d', distro, '--exec', 'bash', '-c', _LAUNCH,
                        'desktop-cpu', worker.as_posix(), model.as_posix()])


def save_renderer_model(model, directory):
    """MJB includes verified geometry; renderer needs no assets or execution from the recording."""
    import mujoco
    p=Path(directory)/'scene.mjb'
    mujoco.mj_saveModel(model,str(p),None)
    return p


def request_frame(seq, timestamp, pose, camera, *, route=None):
    if not isinstance(seq,int) or not 0 < seq <= 0xffffffff:
        raise ValueError('Invalid frame sequence')
    return (json.dumps(dict(seq=seq, t=float(timestamp), pose=list(map(float,pose)),
                            camera=list(map(float,camera)), **({"route": route} if route else {})),
                       separators=(',', ':'), allow_nan=False)+'\n').encode('ascii')


class FrameDecoder:
    def __init__(self):
        self._buf=bytearray()
        self._greeted=False

    def feed(self, data):
        # At most one response and one greeting may be received before the next request.
        if len(self._buf)+len(data)>MAX_JPEG+MAX_GREETING+2*HEADER.size:
            raise ValueError('Renderer response exceeds the frame limit')
        self._buf.extend(data)
        out=[]
        while len(self._buf)>=HEADER.size:
            magic,seq,n=HEADER.unpack_from(self._buf)
            if magic!=MAGIC or not 0<n<=(MAX_JPEG if seq else MAX_GREETING) or self._greeted!=(seq!=0):
                raise ValueError('Malformed renderer frame')
            end=HEADER.size+n
            if len(self._buf)<end:
                break
            out.append((seq,bytes(self._buf[HEADER.size:end])))
            del self._buf[:end]
            self._greeted=True
            if len(out)>2:
                raise ValueError('Unexpected queued renderer frames')
        return out


def parse_greeting(payload, model):
    import mujoco
    info=json.loads(payload)
    strings=('vendor','renderer','version')
    if not isinstance(info,dict) or any(not isinstance(info.get(k),str) or not 0<len(info[k])<512 for k in strings):
        raise ValueError('Invalid WSL CPU renderer identity')
    if ('llvmpipe' not in info['renderer'].lower() or info.get('size')!=list(SIZE) or
        info.get('mujoco')!=mujoco.__version__ or info.get('shape')!=[model.nq,model.nv,model.na]):
        raise ValueError('WSL CPU OpenGL backend or exact model dimensions do not match')
    return info
