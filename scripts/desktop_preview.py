"""LeKiwi native preview. The Qt GUI thread owns the GL context and display data."""
import argparse
import ctypes
import json
from os import getpid
from pathlib import Path
import runpy
import sys
import tempfile
from threading import get_native_id
from time import perf_counter as clock, sleep, thread_time

import mujoco as mj
import numpy as np
from OpenGL import GL
import psutil
from PySide6.QtCore import Qt, QTimer, QEvent
from PySide6.QtGui import QGuiApplication, QSurfaceFormat, QOpenGLContext, QImage, QKeyEvent
from PySide6.QtOpenGL import QOpenGLWindow

from desktop_route_overlay import draw_overlay, route_camera_shift
from desktop_render_backend import record_context, record_context_failure
from desktop_stalls import benchmark_stats, stats
from desktop_tool_context import tool_names
from desktop_stream import RUNTIME, Source, start_source


def gpu_reader():
    try:
        nv = ctypes.WinDLL('nvml.dll')
        handle = ctypes.c_void_p()
        if not nv.nvmlInit_v2() and not nv.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)):
            def read():
                rates = (ctypes.c_uint * 2)()
                if not nv.nvmlDeviceGetUtilizationRates(handle, rates):
                    return rates[0]
            return read
    except (AttributeError, OSError):
        pass
    return lambda: None


class Preview(QOpenGLWindow):
    def __init__(self, source, args):
        super().__init__()
        self.source, self.args = source, args
        self.m = source.model
        self.d = mj.MjData(self.m)
        self.plate = self.m.body('base_plate_layer_2_link').id
        self.object_geom = mj.mj_name2id(self.m, mj.mjtObj.mjOBJ_GEOM, 'object')
        self.camera, self.opt = mj.MjvCamera(), mj.MjvOption()
        self.scene = mj.MjvScene(self.m, maxgeom=2000)
        self.scene.flags[mj.mjtRndFlag.mjRND_REFLECTION] = 0
        self.m.mat_reflectance[:] = 0
        self.reset_camera()
        self.resize(1060, 680)
        self.setTitle(f'LeKiwi   /   {args.mode}   /   {"WSL" if args.live else "本地回放"}    ·    中键环绕    滚轮缩放    Home 复位视角')
        self.context_mj = self.start = self.painted = self.pending = None
        self.samples, self.resources = [], []
        self.gpu = gpu_reader()
        self.process = psutil.Process()
        self.process.cpu_percent()
        self.frameSwapped.connect(self.swapped)
        self.timer = QTimer(self, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.poll)
        if not args.hidden:
            self.timer.start(1)
        self.deadline = clock() + 15
        self.failed = False
        self.error_message = None
        self.reason = 'window_closed'
        self.ended = None
        self.next_segment = 70
        self.dirty = True
        self.drag = None
        self.background = None
        self.fence = None
        self.long_gaps = []
        self.longest_render = None
        self.phase_ms = {}
        self.last_poll = None
        if args.input_test:
            baseline = runpy.run_path(str(Path(__file__).with_name('benchmark-v28-input.py')))
            self.sequence = baseline['input_sequence']()
            self.summary = baseline['summary']
            self.inputs = []
            self.next_key = 10
            self.heartbeat = 9.8
            self.acquired = False
            self.released = False

    def drive_test(self, elapsed):
        if self.source.acks and not self.source.acks[-1][1]['ok']:
            raise RuntimeError(self.source.acks[-1][1])
        if elapsed < 9.8 or self.released:
            return
        if not self.samples or elapsed-self.samples[-1][0] > .25:
            self.source.send('release', id='stale', owner='test')
            raise RuntimeError('画面超过 250 ms 未更新，已撤控')
        if not self.acquired:
            self.source.send('acquire', id='acquire', owner='test')
            self.acquired = True
        if elapsed >= self.heartbeat:
            self.source.send('heartbeat', id=f'h{elapsed}', owner='test')
            self.heartbeat = elapsed + .08
        if elapsed < self.next_key:
            return
        index = len(self.inputs)
        if index == 2*len(self.sequence):
            self.source.send('release', id='release', owner='test')
            self.released = True
            return
        item = self.sequence[index//2]
        kind = QEvent.Type.KeyRelease if index % 2 else QEvent.Type.KeyPress
        event = QKeyEvent(kind, ord(item['key'].upper()), Qt.KeyboardModifier.NoModifier, item['key'])
        self.inputs.append(clock())
        QGuiApplication.sendEvent(self, event)
        self.next_key = elapsed + item['release_ms' if index % 2 else 'hold_ms']/1000

    def input_report(self):
        replies = {msg['id']: (t, msg) for t, msg in self.source.acks}
        if any(not msg['ok'] for _, msg in replies.values()):
            raise RuntimeError(next(msg for _, msg in replies.values() if not msg['ok']))
        final = replies['release'][1]['state']
        if final['controller'] or any(final['base_command']) or final['phase'] != 'ready':
            raise RuntimeError('未确认停轮及释放')
        rows = []
        for item in self.sequence:
            idx = 2*item['index']
            start = self.inputs[idx]
            when, ack = replies[str(idx)]
            first = ack['first_sequence']
            if ack['state']['base_command'][0] * (1 if item['key']=='w' else -1) <= 0:
                raise RuntimeError('按键与命令方向不一致')
            shown, seq = next((self.start+t, s) for t, s in self.samples if s >= first)
            if shown >= self.inputs[idx+1]:
                raise RuntimeError('松键前没有对应画面')
            rows.append(dict(**item, first_sequence=first, swapped=seq,
                             command_ms=(when-start)*1000, swap_ms=(shown-start)*1000))
        return dict(method='Windows perf_counter, Qt key dispatch to WSL midpoint reply / matching swap',
                    command_latency=self.summary([r['command_ms'] for r in rows]),
                    swap_latency=self.summary([r['swap_ms'] for r in rows]), inputs=rows, released=True)

    def prepare_hidden(self):
        # Hidden windows get no Qt expose/paint events. Use their native double
        # buffer directly, and count only successful WGL swaps.
        self.create()
        self.makeCurrent()
        self.background = self.context()
        if not self.background or not self.background.isValid():
            raise RuntimeError('隐藏窗口无法创建 OpenGL 上下文')
        if self.isVisible():
            raise RuntimeError('隐藏窗口意外可见')

    def prepare_swap_chain(self):
        # Establish the driver's swap path before MuJoCo creates mesh display
        # lists. These clear-only swaps precede all poses, inputs and timers.
        gl = ctypes.WinDLL('opengl32')
        gl.wglGetCurrentDC.restype = ctypes.c_void_p
        self.dc = gl.wglGetCurrentDC()
        self.swap = ctypes.WinDLL('gdi32').SwapBuffers
        self.swap.argtypes = [ctypes.c_void_p]
        if not self.dc or not GL.glGetBooleanv(GL.GL_DOUBLEBUFFER):
            raise RuntimeError('需要 WGL 双缓冲窗口')
        for _ in range(3):
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            if not self.swap(self.dc):
                raise RuntimeError('WGL 初始化交换失败')

    def reset_camera(self):
        self.camera.azimuth = 125
        self.camera.elevation = -26
        self.camera.distance = .94
        self.dirty = True

    def initializeGL(self):
        try:
            self._initialize_gl()
        except Exception:
            record_context_failure()
            raise

    def _initialize_gl(self):
        setup = clock()
        if sys.platform == 'win32':
            self.prepare_swap_chain()
        self.m.vis.quality.shadowsize = 1024
        if self.args.hidden:
            self.m.vis.global_.offwidth = round(self.width()*self.devicePixelRatio())
            self.m.vis.global_.offheight = round(self.height()*self.devicePixelRatio())
            self.m.vis.quality.offsamples = 0
        self.context_mj = mj.MjrContext(self.m, mj.mjtFontScale.mjFONTSCALE_100)
        vendor, renderer, version = (GL.glGetString(key).decode(errors="replace")
                                     for key in (GL.GL_VENDOR, GL.GL_RENDERER, GL.GL_VERSION))
        backend = record_context(vendor, renderer, version)
        self.meta = dict(renderer=renderer, gl=version, gl_vendor=vendor, render_backend=backend["effective"],
                         screen_hz=self.screen().refreshRate(), scale=self.devicePixelRatio(),
                         swap_interval=QOpenGLContext.currentContext().format().swapInterval(),
                         mode=self.args.mode, tool=self.source.info['tool'], live=self.args.live, mujoco=mj.__version__,
                         reflections=False, assets=len(self.source.info['files']),
                         shadow_size=1024, samples=int(GL.glGetIntegerv(GL.GL_SAMPLES)),
                         gpu_priority='below_normal' if self.args.hidden else 'default',
                         presentation='hidden FBO + WGL SwapBuffers, no display' if self.args.hidden else 'Qt frameSwapped, no PresentMon')
        self.meta['context_setup_ms'] = round((clock()-setup)*1000, 3)
        print(self.meta, flush=True)

    def mark(self, phase, since):
        if self.args.benchmark:
            ended = clock()
            duration = (ended-since)*1000
            self.phase_ms[phase] = max(self.phase_ms.get(phase, 0), round(duration, 3))
            return ended

    def poll(self):
        now = clock()
        if self.last_poll is not None:
            self.mark('event_loop', self.last_poll)
        elapsed = now-self.start if self.start else 0
        if self.args.input_test:
            self.drive_test(elapsed)
        frame = self.source.sample(elapsed)
        stale = self.source.received is not None and now - self.source.received > 5
        if self.source.error or stale or (not self.start and now > self.deadline):
            print(self.source.error or '等待新姿态超时', file=sys.stderr)
            self.failed = True
            self.reason = self.source.error or 'frame_timeout'
            self.close()
            return
        if self.args.live and self.args.benchmark and (frame is None or frame[0] == 0):
            return
        # Keep the Qt event loop available for control while the GPU renders.
        # Only one frame may be in flight. Pick the newest pose after its swap.
        if self.fence is not None:
            waiting = clock()
            status = GL.glClientWaitSync(self.fence, 0, 0)
            self.mark('fence_poll', waiting)
            if status == GL.GL_WAIT_FAILED:
                raise RuntimeError('GPU 同步失败')
            if status != GL.GL_TIMEOUT_EXPIRED:
                GL.glDeleteSync(self.fence)
                self.fence = None
                self.mark('gpu_ready_after_submit', self.submitted)
                swapping = clock()
                if not self.swap(self.dc):
                    raise RuntimeError('SwapBuffers 失败')
                self.mark('swap', swapping)
                self.swapped()
        if self.fence is None and frame is not None and (frame[:2] != self.painted or self.dirty):
            if self.start is None:
                self.start = now
            self.pending = frame
            if self.background:
                drawing = clock()
                mj.mjr_setBuffer(mj.mjtFramebuffer.mjFB_OFFSCREEN, self.context_mj)
                self.mark('select_buffer', drawing)
                self.paintGL()
                copying = clock()
                w, h = self.meta['pixels']
                if not self.samples or (self.args.snapshot and elapsed >= 1.5):
                    pixels = GL.glReadPixels(0, 0, w, h, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE)
                    if np.ptp(np.frombuffer(pixels, np.uint8)[::4]) < 10:
                        raise RuntimeError('隐藏窗口未绘制有效画面')
                if self.args.snapshot and elapsed >= 1.5:
                    image = QImage(pixels, w, h, QImage.Format.Format_RGBA8888)
                    if not image.flipped(Qt.Orientation.Vertical).save(str(self.args.snapshot)):
                        raise OSError('截图保存失败')
                    self.args.snapshot = None
                rect = mj.MjrRect(0, 0, w, h)
                mj.mjr_blitBuffer(rect, rect, 1, 0, self.context_mj)
                self.mark('copy', copying)
                flushing = clock()
                self.fence = GL.glFenceSync(GL.GL_SYNC_GPU_COMMANDS_COMPLETE, 0)
                GL.glFlush()
                self.mark('flush', flushing)
                self.submitted = clock()
                self.mark('draw_submit', drawing)
            else:
                self.update()
        if not self.start:
            return
        if elapsed >= len(self.resources):
            sampling = clock()
            self.resources.append([round(self.process.cpu_percent(), 1), self.process.memory_info().rss, self.gpu()])
            self.mark('resource_sample', sampling)
        if self.args.benchmark and elapsed >= self.next_segment:
            print(self.next_segment, stats(self.samples, self.next_segment-60, self.next_segment), flush=True)
            self.next_segment += 60
        if self.args.seconds and elapsed >= self.args.seconds:
            self.reason = 'duration'
            self.close()
        self.last_poll = clock()

    def closeEvent(self, event):
        self.timer.stop()
        self.ended = clock()
        if self.background:
            # Keep the native surface current through fence and MuJoCo teardown.
            event.ignore()
            QGuiApplication.quit()
            return
        super().closeEvent(event)

    def paintGL(self):
        if self.pending is None:
            GL.glClear(GL.GL_COLOR_BUFFER_BIT)
            return
        updating = clock()
        generation, seq, self.d.time, pose = self.pending
        self.d.qpos[:] = pose[:self.m.nq]
        self.d.qvel[:] = pose[self.m.nq:self.m.nq+self.m.nv]
        self.d.act[:] = pose[self.m.nq+self.m.nv:]
        mj.mj_forward(self.m, self.d)
        overlay = getattr(self, "manual_route_overlay", None)
        aim = self.d.xpos[self.plate] + [.06, 0, .05]
        shift = getattr(self, "_route_camera_shift", None)
        if overlay is not None and shift is None:
            shift = self._route_camera_shift = route_camera_shift(aim, overlay)
        self.camera.lookat[:] = aim if overlay is None or shift is None else aim + shift
        if self.args.benchmark:
            phase = (clock()-self.start-10) % 180
            self.camera.azimuth = 125 + (phase-120)*6 if phase >= 120 and clock()-self.start >= 10 else 125
        mj.mjv_updateScene(self.m, self.d, self.opt, None, self.camera, mj.mjtCatBit.mjCAT_ALL, self.scene)
        w, h = [round(n*self.devicePixelRatio()) for n in (self.width(), self.height())]
        self.meta['pixels'] = [w, h]
        self.mark('update_scene', updating)
        before = self.source.latest if self.args.benchmark else None
        rendering = clock()
        cpu = thread_time()
        rect = mj.MjrRect(0, 0, w, h)
        mj.mjr_render(rect, self.scene, self.context_mj)
        if overlay is not None:
            center = self.d.geom_xpos[self.object_geom] if self.object_geom >= 0 else None
            draw_overlay(rect, self.scene, overlay, center, pixel_ratio=self.devicePixelRatio())
        ended = self.mark('render', rendering)
        if self.args.benchmark and ended-rendering > .05:
            cpu_ms = round((thread_time()-cpu)*1000, 3)
            after = self.source.latest
            self.phase_ms['render_thread_cpu'] = max(self.phase_ms.get('render_thread_cpu', 0), cpu_ms)
            # Keep a single matched call, not a pair of independent phase peaks.
            wall_ms = (ended-rendering)*1000
            if self.longest_render is None or wall_ms > self.longest_render['wall_ms']:
                self.longest_render = dict(
                    pid=getpid(), tid=get_native_id(), start_perf_s=rendering, end_perf_s=ended,
                    wall_ms=wall_ms, thread_cpu_ms=cpu_ms, pose=(generation, seq),
                    latest_before=before[:2] if before is not None else None,
                    latest_after=after[:2] if after is not None else None)
        self.painted = generation, seq
        self.dirty = False

    def swapped(self):
        if self.painted is not None:
            at = clock()-self.start
            if self.args.benchmark and self.samples and at-self.samples[-1][0] > .1:
                self.long_gaps.append(dict(at=round(at, 4), gap_ms=round((at-self.samples[-1][0])*1000, 3),
                                           phase_max_ms=self.phase_ms, longest_render=self.longest_render))
            self.longest_render = None
            self.phase_ms = {}
            self.samples.append((at, self.painted[1]))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = event.position()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            delta = event.position()-self.drag
            self.drag = event.position()
            self.camera.azimuth -= delta.x()*.35
            self.camera.elevation = np.clip(self.camera.elevation-delta.y()*.3, -89, -2)
            self.dirty = True

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = None

    def wheelEvent(self, event):
        self.camera.distance = np.clip(self.camera.distance * .9**(event.angleDelta().y()/120), .22, 3.)
        self.dirty = True

    def keyPressEvent(self, event):
        if self.args.input_test and event.text() in ('w', 's'):
            self.test_input([event.text()])
        elif event.key() == Qt.Key.Key_Home:
            self.reset_camera()
        elif event.key() == Qt.Key.Key_Escape:
            self.reason = 'escape'
            self.close()

    def keyReleaseEvent(self, event):
        if self.args.input_test and event.text() in ('w', 's'):
            self.test_input([])

    def test_input(self, keys):
        seq = len(self.inputs)-1
        self.source.send('input', id=str(seq), owner='test', seq=seq, keys=keys, remaining_ms=150)

    def report(self):
        if not self.samples:
            raise RuntimeError('没有完成预览')
        elapsed = (self.ended or clock())-self.start
        gpu = [r[2] for r in self.resources if r[2] is not None]
        complete = not self.failed and (not self.args.seconds or self.reason == 'duration')
        result = dict(self.meta, seconds=elapsed, exit_reason=self.reason, complete=complete,
                      system_gpu_percent_mean=round(float(np.mean(gpu)), 1) if gpu else None, total=stats(self.samples, 0, elapsed),
                      cpu_percent_mean=round(float(np.mean([r[0] for r in self.resources])), 1),
                      peak_rss=max(r[1] for r in self.resources))
        if self.source.stream_hz:
            result['received_pose_hz'] = round(self.source.stream_hz, 3)
            result['max_receive_gap_ms'] = round(self.source.max_receive_gap * 1000, 3)
        if self.error_message:
            result['error'] = self.error_message
        result['segments'] = [dict(round=i//3+1, motion=('base','arm','orbit')[i%3],
                                   **stats(self.samples, 10+i*60, 70+i*60))
                              for i in range(9) if elapsed >= 70+i*60]
        if self.args.benchmark:
            result['long_gaps'] = self.long_gaps
            result.update(benchmark_stats(self.samples, elapsed, complete))
        if self.args.input_test and result['complete']:
            try:
                result.update(self.input_report())
            except (KeyError, StopIteration, IndexError, RuntimeError) as exc:
                result.update(complete=False, error=str(exc))
        print({k:v for k,v in result.items() if k not in ('inputs','segments')}, flush=True)
        if self.args.report:
            self.args.report.write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
        if not result['complete']:
            raise RuntimeError(f'预览未完成 {self.reason}')


def run(directory, process, args):
    source = Source(directory, process)
    if source.info.get('mode') != args.mode or source.info.get('tool', {}).get('name') != args.tool:
        raise ValueError('预览场景或末端与所选配置不一致')
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    fmt.setSwapInterval(0)
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QGuiApplication([])
    window = Preview(source, args)

    def fail(kind, error, tb):
        sys.__excepthook__(kind, error, tb)
        window.failed = True
        window.error_message = str(error)
        window.reason = 'exception'
        app.exit(1)

    sys.excepthook = fail
    if args.hidden:
        window.prepare_hidden()
    else:
        window.show()
    if args.snapshot and not args.hidden:
        QTimer.singleShot(1500, lambda: window.grabFramebuffer().save(str(args.snapshot)))
    if args.live and args.benchmark:
        source.send('reset', id='align')
    if args.hidden:
        # Windows can coalesce hidden Qt timer ticks to ~15.6 ms. Python 3.13
        # uses a high-resolution waitable timer without changing system timers.
        try:
            while window.ended is None and not window.failed:
                app.processEvents()
                window.poll()
                sleep(.001)
        except Exception as error:
            fail(type(error), error, error.__traceback__)
    else:
        app.exec()
    if not args.hidden:
        window.makeCurrent()
    if window.fence is not None:
        GL.glDeleteSync(window.fence)
    if window.context_mj:
        window.context_mj.free()
    (window.background or window).doneCurrent()
    window.report()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--mode', choices=['push', 'grasp'], default='push')
    parser.add_argument('--tool', choices=tool_names(), default='claw')
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--hidden', action='store_true')
    parser.add_argument('--benchmark', action='store_true')
    parser.add_argument('--seconds', type=float)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--snapshot', type=Path)
    parser.add_argument('--input-test', action='store_true')
    args = parser.parse_args()
    if args.tool == 'plate' and (args.mode != 'push' or args.input_test):
        parser.error('推板仅支持推物场景')
    if args.input_test:
        if args.benchmark or args.seconds or args.snapshot:
            parser.error('--input-test 单独运行')
        args.mode, args.live, args.hidden, args.seconds = 'grasp', True, True, 30
    if args.hidden:
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
        # D3DKMT_SCHEDULINGPRIORITYCLASS_BELOW_NORMAL for this process only.
        if ctypes.windll.gdi32.D3DKMTSetProcessSchedulingPriorityClass(ctypes.c_void_p(-1), 1):
            raise RuntimeError('无法降低后台 GPU 调度优先级')
    if args.benchmark and args.seconds is not None:
        parser.error('--benchmark 固定为 550 秒')
    if args.benchmark:
        args.seconds = 550
    if args.seconds is not None and not 0 < args.seconds < float('inf'):
        parser.error('--seconds 须为正的有限数值')
    if args.hidden and not args.seconds:
        parser.error('隐藏运行需指定 --seconds 或 --benchmark')
    RUNTIME.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME) as folder:
        directory = Path(folder)
        process = start_source(directory, args)
        try:
            run(directory, process, args)
        finally:
            if process:
                process.stdin.close()
                process.wait(timeout=15)


if __name__ == '__main__':
    main()
