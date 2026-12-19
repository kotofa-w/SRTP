"""Qt presentation for verified software MuJoCo images from a local WSL worker.

The worker never receives controls. It sees an immutable model, copied sampled poses,
and camera parameters only. The GUI has at most one request in flight and keeps the
latest input; an accepted, newly painted frame is necessary for live control.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter
from types import SimpleNamespace

from PySide6.QtCore import QObject, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QSizePolicy, QWidget

from desktop_cpu_transport import (FRAME_LIMIT_MS, SIZE, WSL_STARTUP_LIMIT_MS, FrameDecoder,
                                   parse_greeting, renderer_command, request_frame, save_renderer_model)
from desktop_render_backend import classify_context, record_context

WIDTH, HEIGHT = SIZE
FRAME_AGE = .25


class ImageWorker(QObject):
    """An asynchronous, strictly bounded transport owned by one viewport."""

    image_ready = Signal(object, object)
    failed = Signal(str)

    def __init__(self, model, parent):
        super().__init__(parent)
        self.model = model
        self.directory = None
        self.identity = None
        self.pending = None
        self.error = ""
        self.closed = False
        self.started_once = False
        self.seq = 0
        self.last_stderr = bytearray()
        self.decoder = FrameDecoder()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.readyReadStandardError.connect(self._stderr)
        self.process.finished.connect(self._exited)
        self.process.errorOccurred.connect(self._process_error)
        self.watch = QTimer(self, singleShot=True)
        self.watch.timeout.connect(self._timed_out)

    def start(self):
        if self.closed or self.started_once:
            return
        self.started_once = True
        try:
            self.directory = TemporaryDirectory(prefix="srtp-cpu-view-")
            path = save_renderer_model(self.model, Path(self.directory.name))
            program, arguments = renderer_command(path)
            self.watch.start(WSL_STARTUP_LIMIT_MS)
            self.process.start(program, arguments)
        except Exception:
            self._fail("无法启动 WSL CPU 三维渲染。")

    @property
    def available(self):
        return self.identity is not None and not self.pending and not self.error and not self.closed

    def send(self, frame, source_time, camera, *, route=None):
        if not self.available:
            return False
        self.seq += 1
        token, timestamp, pose = frame
        try:
            payload = request_frame(self.seq, timestamp, pose,
                                    (camera.azimuth, camera.elevation, camera.distance), route=route)
            self.pending = self.seq, token, source_time
            self.watch.start(FRAME_LIMIT_MS)
            if self.process.write(payload) != len(payload):
                raise OSError("short write")
        except Exception:
            self._fail("无法向 WSL CPU 视口提交姿态。")
            return False
        return True

    def _stderr(self):
        self.last_stderr.extend(bytes(self.process.readAllStandardError()))
        if len(self.last_stderr) > 2048:
            del self.last_stderr[:-2048]

    def _read(self):
        data = bytes(self.process.readAllStandardOutput())
        if self.closed or self.error:
            return
        try:
            for seq, payload in self.decoder.feed(data):
                if not seq:
                    if self.identity is not None or self.pending is not None:
                        raise ValueError("duplicate greeting")
                    self.identity = parse_greeting(payload, self.model)
                    if classify_context(self.identity["vendor"], self.identity["renderer"]) != "software":
                        raise ValueError("not a verified software OpenGL context")
                    self.watch.stop()
                    continue
                if self.identity is None or self.pending is None or self.pending[0] != seq:
                    raise ValueError("unexpected response")
                _, token, source_time = self.pending
                self.pending = None
                self.watch.stop()
                image = QImage.fromData(payload, "JPEG")
                if image.isNull() or (image.width(), image.height()) != (WIDTH, HEIGHT):
                    raise ValueError("invalid frame")
                self.image_ready.emit((token, source_time), image)
                if self.closed:
                    return
        except Exception:
            self._fail("WSL CPU 视口返回了无效帧或不匹配的场景。")

    def _exited(self, *_):
        if not self.closed:
            self._stderr()
            self._fail("WSL CPU 渲染进程已结束。")

    def _process_error(self, *_):
        if not self.closed:
            self._fail("WSL CPU 渲染进程不可用。")

    def _timed_out(self):
        self._fail("WSL CPU 视口等待超时。")

    def _fail(self, message):
        if self.closed or self.error:
            return
        self.error = message
        self.watch.stop()
        self.pending = None
        self.failed.emit(message)

    def dispose(self):
        if self.closed:
            return
        self.closed = True
        self.watch.stop()
        self.pending = None
        if self.process.state() != QProcess.ProcessState.NotRunning:
            self.process.closeWriteChannel()
            if not self.process.waitForFinished(160):
                self.process.terminate()
                if not self.process.waitForFinished(220):
                    self.process.kill()
                    self.process.waitForFinished(220)
        if self.directory and self.process.state() == QProcess.ProcessState.NotRunning:
            self.directory.cleanup()
            self.directory = None


class CpuImageView(QWidget):
    """The existing camera gestures, rendered off-process and painted by native Qt."""

    failed_render = Signal()
    wsl_cpu_view = True

    def __init__(self, model, *, worker_class=ImageWorker):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(245, 165)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.camera = SimpleNamespace(azimuth=125.0, elevation=-26.0, distance=.94)
        self.dirty = True
        self.drag = None
        self.image = None
        self.render_error = None
        self._frame = None
        self._queued_paint = None
        self._reported = False
        self._disposed = False
        self._last_requested = None
        self.worker = worker_class(model, self)
        self.worker.image_ready.connect(self._received)
        self.worker.failed.connect(self._failed)
        self.poll = QTimer(self, interval=25)
        self.poll.timeout.connect(self._request)

    def minimumSizeHint(self):
        return QSize(245, 165)

    def showEvent(self, event):
        super().showEvent(event)
        if not self._disposed and not self.render_error:
            self.worker.start()
            self.poll.start()

    def hideEvent(self, event):
        self.poll.stop()
        super().hideEvent(event)

    def _request(self):
        if not self.isVisible() or self.render_error or not self.worker.available:
            return
        sample = self._latest()
        if sample is None:
            return
        frame, source_time = sample
        if self.dirty or frame[0] != self._last_requested:
            route = getattr(self, '_route_request', None)
            if self.worker.send(frame, source_time, self.camera, **({'route': route} if route else {})):
                self._last_requested = frame[0]
                self.dirty = False

    def _received(self, receipt, image):
        if self._disposed or self.render_error:
            return
        if not self._accept(receipt):
            # If a scrub briefly moved away and back, this index can be
            # immediately requested again instead of remaining suppressed.
            self.dirty = True
            return
        self.image = image
        self._frame = receipt[0]
        self._queued_paint = receipt
        self.update()

    def _failed(self, reason):
        if not self.render_error:
            self.render_error = reason
            self.poll.stop()
            self.image = None
            self._queued_paint = None
            self.update()
            self.failed_render.emit()

    def reset_camera(self):
        self.camera.azimuth, self.camera.elevation, self.camera.distance = 125., -26., .94
        self.dirty = True

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = event.position()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            delta = event.position() - self.drag
            self.drag = event.position()
            self.camera.azimuth -= delta.x() * .35
            self.camera.elevation = min(-2, max(-89, self.camera.elevation - delta.y() * .3))
            self.dirty = True
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.MiddleButton:
            self.drag = None
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        self.camera.distance = min(3., max(.22, self.camera.distance * .9 ** (event.angleDelta().y() / 120)))
        self.dirty = True
        event.accept()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#edf3f9"))
        try:
            receipt = self._queued_paint
            self._queued_paint = None
            current = self._accept(receipt) if receipt is not None else self._image_current()
            if self.image is None or not current:
                if receipt is not None:
                    self.dirty = True
                painter.setPen(QColor("#5f646c"))
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                                 self.render_error or "正在等待新的 CPU 三维画面…")
                return
            size = self.image.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            target = self.rect()
            target.setSize(size)
            target.moveCenter(self.rect().center())
            painter.drawImage(target, self.image)
            if receipt is not None and self._accept(receipt):
                self._painted(receipt)
                if not self._reported:
                    info = self.worker.identity
                    record_context(info["vendor"], info["renderer"], info["version"])
                    self._reported = True
            caption = self._caption()
            if caption:
                painter.setPen(QColor("#202124"))
                text = self.rect().adjusted(8, 4, -8, -4)
                painter.drawText(text, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight, caption)
        finally:
            painter.end()

    def _accept(self, receipt):
        return True

    def _image_current(self):
        return True

    def _painted(self, receipt):
        pass

    def _caption(self):
        return "CPU 三维 · WSL"

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        self.poll.stop()
        self._queued_paint = None
        self.worker.dispose()


class CpuLiveViewport(CpuImageView):
    """A live presentation adapter, implementing only the existing view contract."""

    def __init__(self, source, *, worker_class=ImageWorker):
        super().__init__(source.model, worker_class=worker_class)
        self.source = source
        self.presented = 0.
        self.last_pose = None
        self._source_time = 0.
        self.setAccessibleName("CPU 三维采集视口")

    def set_route_overlay(self, overlay, *, reframe=True):
        if overlay != getattr(self, '_route_overlay', None):
            self._route_overlay = overlay
            self._route_request = dict(overlay, reframe=reframe) if overlay else None
            self.dirty = True

    def _latest(self):
        sample = self.source.sample(0)
        received = self.source.received
        if (sample is None or received is None or self.source.sample(0) is not sample
                or perf_counter() - received >= FRAME_AGE):
            return None
        generation, sequence, timestamp, pose = sample
        return ((generation, sequence), timestamp, pose), received

    def _generation(self):
        sample = self.source.sample(0)
        return sample[0] if sample is not None else None

    def _accept(self, receipt):
        token, source_time = receipt
        return (token[0] == self._generation() and perf_counter() - source_time < FRAME_AGE
                and (self.last_pose is None or token >= self.last_pose))

    def _image_current(self):
        return bool(self._frame and self._frame[0] == self._generation()
                    and (self._queued_paint is not None or perf_counter() - self._source_time < FRAME_AGE))

    def _painted(self, receipt):
        token, source_time = receipt
        if token != self.last_pose:
            self.presented = monotonic()
            self.last_pose = token
            self._source_time = source_time

    def frame_fresh(self):
        return bool(self.last_pose and self.isVisible() and not self._disposed and not self.render_error
                    and self.last_pose[0] == self._generation()
                    and perf_counter() - self._source_time < FRAME_AGE)

    def _request(self):
        # Immediately replace an old-generation image with a neutral placeholder.
        if self.image is not None and not self._image_current():
            self.image = None
            self.update()
        super()._request()


class CpuReplayViewport(CpuImageView):
    def __init__(self, pose, *, worker_class=ImageWorker):
        super().__init__(pose.model, worker_class=worker_class)
        self.pose = pose
        self.requested_index = self.presented_index = None
        self.playing = False
        self.setAccessibleName("CPU 三维仿真回看")

    def make_container(self):
        return self

    def present(self, index, *, playing=False):
        if self.requested_index != index or self.playing != playing:
            self.playing = playing
            self.requested_index = index
            self.update()

    def _latest(self):
        index = self.requested_index
        if index is None:
            return None
        return ((index, float(self.pose.timestamps[index]), self.pose.frame(index)), monotonic())

    def _accept(self, receipt):
        if self.requested_index is None:
            return False
        return abs(receipt[0] - self.requested_index) <= (12 if self.playing else 0)

    def _image_current(self):
        return self._frame is not None and self._accept((self._frame, None))

    def _painted(self, receipt):
        self.presented_index = receipt[0]

    def _caption(self):
        if self.presented_index is None:
            return "CPU 三维 · WSL"
        return f"CPU 三维 · 显示第 {self.presented_index + 1} 帧"

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Home:
            self.reset_camera()
            event.accept()
        else:
            super().keyPressEvent(event)
