"""Private workbench display policy; never changes WSL camera or simulation physics."""
import os
import re
import sys

from desktop_cpu_transport import cpu_available

MODES = ('auto', 'rtx', 'cpu')
CPU_UNAVAILABLE = ('当前系统找不到 Windows 工作台的 WSL CPU 三维渲染入口。'
                   '可选择自动或 RTX 优先。')
WAITING = '等待实际 MuJoCo 三维视口初始化。'

_requested = 'auto'
_launch = 'auto'
_startup_reason = ''
_status = dict(requested=_requested, launch=_launch, effective='pending',
               renderer=None, vendor=None, version=None, reason=WAITING)


def configure_renderer(requested):
    """Read once before QApplication; a malformed or unavailable preference never prevents launch."""
    global _requested, _launch, _startup_reason, _status
    _requested = requested if requested in MODES else 'auto'
    _launch = _requested
    _startup_reason = ''
    if requested not in MODES:
        _startup_reason = '无法识别保存的渲染设置，已使用自动。'
    elif _requested == 'cpu' and not cpu_available():
        _launch = 'auto'
        _startup_reason = f'{CPU_UNAVAILABLE} 本次启动使用自动。'
    elif _requested == 'rtx':
        if sys.platform == 'win32':
            # Qt honors this per-process hint before constructing QApplication.
            # It requests desktop GL, not an adapter. Windows/driver selects the GPU.
            os.environ['QT_OPENGL'] = 'desktop'
        else:
            _launch = 'auto'
            _startup_reason = '此处的 RTX 优先仅适用于 Windows 工作台，本次启动使用自动。'
    _status = dict(requested=_requested, launch=_launch, effective='pending',
                   renderer=None, vendor=None, version=None,
                   reason=' '.join(filter(None, (_startup_reason, WAITING))))
    return renderer_status()


def renderer_status():
    return dict(_status, cpu_supported=cpu_available())


def classify_context(vendor, renderer):
    identity = f'{vendor} {renderer}'.lower()
    if not vendor or not renderer:
        return 'unverified'
    if any(name in identity for name in ('llvmpipe', 'softpipe', 'swrast', 'swiftshader',
                                        'software rasterizer', 'basic render driver', 'gdi generic', 'lavapipe')):
        return 'software'
    # Only an actual NVIDIA RTX device, not a package, UI label, vendor, or GPU list.
    if 'nvidia' in identity and re.search(r'\brtx\b', renderer, re.IGNORECASE):
        return 'rtx'
    if any(name in identity for name in ('nvidia', 'amd', 'radeon', 'intel', 'qualcomm', 'apple')):
        return 'hardware'
    return 'unverified'


def record_context(vendor, renderer, version):
    effective = classify_context(vendor, renderer)
    if _launch == 'cpu' and effective == 'software':
        note = '已确认实际 MuJoCo 三维画面由 WSL llvmpipe CPU 渲染。节奏可能较 RTX 慢。'
    elif _launch == 'cpu':
        note = '实际视口不是所请求的 CPU 软件渲染，未确认 CPU 模式。'
    elif _launch == 'rtx' and effective != 'rtx':
        note = '未取得可验证的 RTX，使用驱动实际提供的 OpenGL；没有强制更改系统显卡配置。'
    elif effective == 'rtx':
        note = '已从实际 MuJoCo 三维视口确认 RTX。'
    else:
        note = '下方信息来自实际 MuJoCo 三维视口。'
    _status.update(effective=effective, renderer=renderer, vendor=vendor, version=version,
                   reason=' '.join(filter(None, (_startup_reason, note))))
    return renderer_status()


def record_context_failure():
    _status.update(effective='error', renderer=None, vendor=None, version=None,
                   reason=' '.join(filter(None, (_startup_reason, 'MuJoCo 三维视口初始化失败，未确认任何渲染后端。'))))

def fallback_to_native(reason):
    """Keep the requested CPU preference; allow this launch to recover through native auto."""
    global _launch, _startup_reason
    if _launch == 'cpu':
        _launch='auto'
        detail=str(reason).strip()[:180]
        _startup_reason=('WSL CPU 三维渲染不可用，本次切回自动。本次回退不会自动恢复操控。'
                         + (' ' + detail if detail else ''))
        _status.update(launch=_launch,effective='pending',renderer=None,vendor=None,version=None,
                       reason=' '.join((_startup_reason,WAITING)))
    return renderer_status()
