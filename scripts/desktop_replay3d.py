"""Exact recorded poses use the same native MuJoCo viewport as live capture."""
from types import SimpleNamespace

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QOpenGLContext
from PySide6.QtWidgets import QWidget

from desktop_preview import Preview


class ReplayViewport(Preview):
    """Render the timeline's latest selected state, without a source or physics timer."""

    failed_render = Signal()

    def __init__(self, pose):
        self.pose = pose
        self.render_failed = self.closed = False
        self.requested_index = self.presented_index = None
        super().__init__(SimpleNamespace(model=pose.model, info=pose.manifest), SimpleNamespace(
            mode=pose.manifest["mode"], live=False, input_test=False, benchmark=False, hidden=False))
        self.timer.stop()

    def make_container(self):
        # Match the live viewport: select the WGL pixel format before the child
        # inherits a QWidget raster DC. Other desktop platforms use their Qt context.
        self.create()
        self.makeCurrent()
        context = self.context()
        self.doneCurrent()
        if context is None or not context.isValid():
            raise RuntimeError("无法创建三维回看的 OpenGL 上下文。")
        widget = QWidget.createWindowContainer(self)
        widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        widget.setAccessibleName("三维仿真回看")
        return widget

    def _error(self):
        if not self.render_failed:
            self.render_failed = True
            self.failed_render.emit()

    def initializeGL(self):
        if not self.closed:
            self.context().aboutToBeDestroyed.connect(self._free_context)
            try:
                super().initializeGL()
            except Exception:
                self._error()

    def present(self, index):
        if not self.closed and not self.render_failed and index != self.requested_index:
            self.pending = (0, index, float(self.pose.timestamps[index]), self.pose.frame(index))
            self.requested_index = index
            self.update()

    def paintGL(self):
        if self.closed or self.render_failed:
            return
        try:
            super().paintGL()
        except Exception:
            self._error()

    def swapped(self):
        if not self.closed and not self.render_failed and self.painted is not None:
            self.presented_index = self.painted[1]

    def reset_camera(self):
        super().reset_camera()
        self.update()

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        if self.drag is not None:
            self.update()

    def wheelEvent(self, event):
        super().wheelEvent(event)
        self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Home:
            self.reset_camera()
            event.accept()
        else:
            event.ignore()

    def _free_context(self):
        if self.context_mj is not None:
            context = self.context()
            self.makeCurrent()
            try:
                if context is not None and QOpenGLContext.currentContext() == context:
                    self.context_mj.free()
            finally:
                self.context_mj = None
                self.doneCurrent()

    def dispose(self):
        self.closed = True
        self.pending = None
        self.timer.stop()
        self._free_context()
