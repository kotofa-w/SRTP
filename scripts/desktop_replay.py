"""Native, local-only view of recorded SRTP samples. Never steps physics or starts training."""
from dataclasses import dataclass
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout, QCheckBox, QComboBox, QHBoxLayout, QLabel, QPushButton, QSlider, QSplitter,
    QStackedWidget, QToolTip, QVBoxLayout, QWidget,
)

from experiment_desk_review import record_tool

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "extension"))
from srtp_lekiwi.data import trajectory_tool
from srtp_lekiwi.tools import resolve_tool, tool_label
from srtp_lekiwi.replay_labels import GROUPS


@dataclass(frozen=True)
class Episode:
    key: int
    states: np.ndarray
    actions: np.ndarray
    elapsed: np.ndarray


@dataclass(frozen=True)
class ReplayData:
    episodes: tuple[Episode, ...]
    tool: str
    recorded: bool = True
    pose: object | None = None
    pose_error: bool = False


def load_replay(path, expected_tool=None, *, recorded=True):
    """Load a verified-provenance NPZ; preserve contiguous episode boundaries."""
    path = Path(path)
    sidecar = path.with_suffix(".json")
    if sidecar.is_symlink() or (sidecar.exists() and not sidecar.is_file()):
        raise ValueError("轨迹来源文件无效。")
    info = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else {}
    with path.open('rb') as stream, np.load(stream, allow_pickle=False) as data:
        tool = trajectory_tool(info, data)
        if expected_tool is not None and tool != resolve_tool(expected_tool).to_dict():
            raise ValueError("回看轨迹和记录的末端不一致。")
        try:
            states, actions, ts = (np.asarray(data[k], dtype=float) for k in
                                   ("states", "actions", "timestamps"))
        except KeyError as error:
            raise ValueError("回看缺少状态、动作或时间戳。") from error
        n = states.shape[0] if states.ndim == 2 else 0
        keys = data["episode_index"] if "episode_index" in data else np.zeros(n, dtype=int)
    if (not n or states.shape != (n, 15) or actions.shape != (n, 9) or ts.shape != (n,)
            or keys.shape != (n,) or keys.dtype.kind not in "iu"
            or any(not np.isfinite(a).all() for a in (states, actions, ts))):
        raise ValueError("回看需要有限的 15 列状态、9 列动作和匹配的时间戳／回合。")
    cuts = np.r_[0, np.flatnonzero(keys[1:] != keys[:-1]) + 1, n]
    seen, episodes = set(), []
    states.setflags(write=False)
    actions.setflags(write=False)
    for start, end in zip(cuts[:-1], cuts[1:]):
        key = int(keys[start])
        if key < 0 or key in seen:
            raise ValueError("同一回合的帧必须连续。")
        elapsed = ts[start:end] - ts[start]
        if not np.isfinite(elapsed).all() or np.any(np.diff(elapsed) < 0):
            raise ValueError("回合内的时间戳必须保持有限且不倒退。")
        elapsed.setflags(write=False)
        seen.add(key)
        episodes.append(Episode(key, states[start:end], actions[start:end], elapsed))
    pose, pose_error = None, False
    # A 3D asset is optional. If its own validation fails, the independently
    # validated 2D track and signals remain usable. Legacy records stay 2D.
    if "replay3d" in (info.get("metadata") or {}):
        try:
            from replay3d_data import load_pose_replay
            if len(episodes) != 1:
                raise ValueError("当前三维记录只支持一个连续回合。")
            pose = load_pose_replay(path)
            if pose is None or not np.array_equal(pose.timestamps, ts):
                raise ValueError("三维帧与回看时间轴未逐帧对齐。")
        except Exception:
            pose, pose_error = None, True
    return ReplayData(tuple(episodes), tool["name"], recorded, pose, pose_error)


def load_record_replay(desk, record, *, rollout=False):
    """Resolve the known desk record under its managed directory, never external paths."""
    root = Path(desk.runs).resolve(strict=True)
    if rollout:
        path = Path(desk.artifact_path(record["id"], "rollout_trajectory"))
    else:
        relative = Path(record.get("trajectory") or "")
        if relative.is_absolute() or not relative.parts or ".." in relative.parts:
            raise ValueError("没有可回看的本地轨迹。")
        path = root / relative
    resolved = path.resolve(strict=True)
    if path.is_symlink() or not resolved.is_relative_to(root) or resolved.suffix.lower() != ".npz":
        raise ValueError("回看只接受实验台目录中的 NPZ 轨迹。")
    # Old standalone model rows may not state their tool. When present, explicit
    # parent metadata applies to rollout as well as original trajectory provenance.
    expected = record_tool(record, default=None) if rollout else record_tool(record)
    return load_replay(resolved, expected, recorded=not rollout)



COLORS = ("#167ac6", "#c8463a", "#15845a", "#8234b3", "#b86d11", "#16868f", "#bf4189", "#6b6fb4", "#5a651d")


def gap_mask(elapsed):
    """Flag gaps much longer than the recorded positive frame cadence."""
    dt = np.diff(elapsed)
    positive = dt[dt > 0]
    step = float(np.median(positive)) if len(positive) else 1.0 / 30
    return dt > max(.5, 8 * step), step


def playback_times(elapsed, *, frame_axis=False, skip_gaps=True):
    """Return the playback clock separately; displays always use recorded elapsed time."""
    gaps, step = gap_mask(elapsed)
    if frame_axis or (len(elapsed) > 1 and elapsed[-1] == 0):
        return np.arange(len(elapsed), dtype=float) * step
    if not skip_gaps or not gaps.any():
        return elapsed
    return np.r_[0., np.cumsum(np.where(gaps, step, np.diff(elapsed)))]


def _line(color, size=1):
    return QPen(QColor(color), size)


def _quad(xy):
    return QPolygonF([QPointF(float(x), float(y)) for x, y in xy])


def envelope_indices(y, limit=650):
    """Retain min/max spikes of each bucket to keep long-series draws responsive."""
    if len(y) <= limit * 2:
        return np.arange(len(y))
    size = (len(y) + limit - 1) // limit
    blocks = len(y) // size
    groups = y[:blocks * size].reshape(blocks, size)
    starts = np.arange(blocks) * size
    return np.unique(np.r_[0, starts + groups.argmin(1), starts + groups.argmax(1),
                           np.arange(blocks * size, len(y)), len(y) - 1])


class ReplayMap(QWidget):
    """Recorded XY and yaw with equal scales; no inferred mesh or contact pose."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(270, 250)
        self.setMouseTracking(True)
        self.setToolTip("滚轮缩放 · 右键拖动平移 · 双击复位")
        self.states = None
        self.index = 0
        self.visible_paths = [True, True]
        self.drag = None

    def set_episode(self, episode):
        self.states = None if episode is None else episode.states
        self.index = 0
        if self.states is not None:
            pts = self.states[:, [6, 7, 9, 10]].reshape(-1, 2)
            self.center = (pts.min(0) + pts.max(0)) / 2
            self.span = np.ptp(pts, axis=0) + .32
        self.reset()

    def reset(self):
        self.zoom = 1.
        self.offset = QPointF()
        self.update()

    def scale(self):
        return min(max(1, self.width() - 26) / self.span[0],
                   max(1, self.height() - 52) / self.span[1]) * self.zoom

    def transform(self, p):
        k = self.scale()
        x, y = (p - self.center) * [k, -k]
        return QPointF(float(x) + self.width() / 2 + self.offset.x(),
                       float(y) + self.height() / 2 + 10 + self.offset.y())

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#f7f9fc"))
        painter.setPen(_line("#5f646c"))
        painter.drawText(12, 18, "轨迹顶视｜世界 X →、Y ↑（m）")
        if self.states is None:
            return
        plot = QRectF(8, 27, self.width() - 16, self.height() - 35)
        painter.setClipRect(plot)
        state = self.states[self.index]
        for i, col in enumerate((6, 9)):
            if not self.visible_paths[i]:
                continue
            color = "#167ac6" if i == 0 else "#c8463a"
            path = self.states[:, col:col + 2]
            pieces = path[::max(1, (len(path) + 799) // 800)]
            stroke = QColor(color)
            stroke.setAlpha(115)
            painter.setPen(QPen(stroke, 2))
            painter.drawPolyline(QPolygonF([self.transform(p) for p in np.vstack((pieces, path[-1]))]))
            pos = self.transform(state[col:col + 2])
            painter.setPen(_line(color, 2))
            painter.setBrush(QColor(color))
            radius = min(22, max(4, (.025 if i == 0 else .02) * self.scale()))
            painter.drawEllipse(pos, radius, radius)
            painter.drawText(pos + QPointF(radius + 6, -radius - 3), "底盘" if i == 0 else "方块")
            if i == 0:
                painter.save()
                painter.translate(pos)
                painter.rotate(-float(np.degrees(state[8])))
                tip = min(self.width(), .12 * self.scale())
                painter.drawLine(QPointF(), QPointF(tip, 0))
                painter.drawPolygon(_quad(((tip, 0), (tip - 8, 4), (tip - 8, -4))))
                painter.restore()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.RightButton:
            self.drag = event.position()
            event.accept()

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.offset += event.position() - self.drag
            self.drag = event.position()
            self.update()
        elif self.states is not None:
            pos = event.position()
            for tag, col in (("底盘", 6), ("方块", 9)):
                p = self.states[self.index, col:col + 2]
                d = self.transform(p) - pos
                if d.x() ** 2 + d.y() ** 2 <= 25 ** 2:
                    QToolTip.showText(event.globalPosition().toPoint(), f"{tag} X {p[0]:.4f} m，Y {p[1]:.4f} m", self)
                    return

    def mouseReleaseEvent(self, _event):
        self.drag = None

    def mouseDoubleClickEvent(self, _event):
        self.reset()

    def wheelEvent(self, event):
        if self.states is None:
            return
        zoom = self.zoom
        self.zoom = float(np.clip(zoom * 1.18 ** (event.angleDelta().y() / 120), .2, 20))
        anchor = event.position() - QPointF(self.width() / 2, self.height() / 2 + 10)
        self.offset = anchor - (anchor - self.offset) * (self.zoom / zoom)
        self.update()
        event.accept()


class ReplayPlot(QWidget):
    """Four sets of original-valued channels; a common x range and sample cursor."""
    seek = Signal(int)

    def __init__(self):
        super().__init__()
        self.setMinimumSize(375, 245)
        self.setMouseTracking(True)
        self.episode = None
        self.group = self.index = 0
        self.frame_axis = False
        self.gaps = np.empty(0, dtype=bool)
        self.trace = None
        self.cache_key = None
        self.drag = None
        self.scrubbing = False
        self.right_drag_reference = None
        self.setToolTip("左键拖动定位 · 滚轮缩放 X · Ctrl+滚轮缩放 Y · 右键拖动平移 · 双击复位")
        self.reset()

    def set_episode(self, episode):
        self.episode = episode
        self.gaps = gap_mask(episode.elapsed)[0] if episode is not None else np.empty(0, dtype=bool)
        self.index = 0
        self.reset()

    def reset(self):
        self.x_view = self.y_view = None
        self.cache_key = None
        self.update()

    def set_group(self, group, selected):
        self.group, self.selected = group, tuple(selected)
        self.y_view = None
        self.cache_key = None
        self.update()

    def plot_rect(self):
        return QRectF(55, 16, max(1, self.width() - 73), max(1, self.height() - 51))

    def horizontal(self):
        return np.arange(len(self.episode.elapsed), dtype=float) if self.frame_axis else self.episode.elapsed

    def _setup(self, clip):
        x = self.horizontal()
        selected = self.selected
        _, _, lo, hi = GROUPS[self.group]
        values = (self.episode.actions if self.group == 3 else self.episode.states)[:, lo:hi]
        x0, x1 = self.x_view or (0., max(float(x[-1]), 1. if self.frame_axis else .001))
        low = max(0, np.searchsorted(x, x0) - 1)
        high = min(len(x), np.searchsorted(x, x1, side="right") + 1)
        y = values[low:high]
        if selected and len(y):
            visible = y[:, selected]
            ymin, ymax = float(visible.min()), float(visible.max())
            pad = max((ymax - ymin) * .08, abs(ymin) * .02, .001)
            y0, y1 = self.y_view or (ymin - pad, ymax + pad)
        else:
            y0, y1 = self.y_view or (0., 1.)
        def px(xs): return clip.left() + (xs - x0) / (x1 - x0) * clip.width()
        def py(ys): return clip.bottom() - (ys - y0) / (y1 - y0) * clip.height()
        traces = []
        for k in selected:
            offsets = envelope_indices(y[:, k])
            traces.append((k, _quad(zip(px(x[low:high][offsets]), py(y[:, k][offsets])))))
        self.trace = (x, values, (x0, x1), (y0, y1), traces)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#ffffff"))
        if self.episode is None:
            return
        clip = self.plot_rect()
        key = self.width(), self.height(), self.x_view, self.y_view, self.frame_axis
        if self.cache_key != key:
            self._setup(clip)
            self.cache_key = key
        x, values, (x0, x1), (y0, y1), traces = self.trace
        def px(v): return clip.left() + (v - x0) / (x1 - x0) * clip.width()
        def py(v): return clip.bottom() - (v - y0) / (y1 - y0) * clip.height()
        for f in np.linspace(0, 1, 5):
            xx, yy = clip.left() + f * clip.width(), clip.bottom() - f * clip.height()
            p.setPen(_line("#e4e9f0"))
            p.drawLine(QPointF(clip.left(), yy), QPointF(clip.right(), yy))
            p.drawLine(QPointF(xx, clip.top()), QPointF(xx, clip.bottom()))
            p.setPen(_line("#5f646c"))
            p.drawText(QRectF(2, yy - 9, 47, 18), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                       f"{(y0 + f * (y1 - y0)):.3g}")
            tick = x0 + f * (x1 - x0)
            label = str(round(tick) + 1) if self.frame_axis else f"{tick:.3g}"
            p.drawText(QRectF(xx - 21, clip.bottom() + 4, 42, 18), Qt.AlignmentFlag.AlignCenter, label)
        p.drawText(QRectF(clip.left(), clip.bottom() + 19, clip.width(), 16), Qt.AlignmentFlag.AlignCenter,
                   "帧（从 1 起）" if self.frame_axis else "记录时间（s）")
        p.save()
        p.setClipRect(clip)
        p.setPen(_line("#8d9bae"))
        if not traces:
            p.drawText(clip, Qt.AlignmentFlag.AlignCenter, "勾选信号以绘制曲线")
        for gap in np.flatnonzero(self.gaps) if not self.frame_axis else ():
            if x0 < x[gap + 1] and x[gap] < x1:
                gx = px((x[gap] + x[gap + 1]) * .5)
                p.setPen(QPen(QColor("#c38e44"), 1, Qt.PenStyle.DotLine))
                p.drawLine(QPointF(gx, clip.top()), QPointF(gx, clip.bottom()))
        at = px(x[self.index])
        p.setPen(QPen(QColor("#56678a"), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(at, clip.top()), QPointF(at, clip.bottom()))
        for k, poly in traces:
            color = COLORS[k]
            p.setPen(_line(color, 1.6))
            p.drawPolyline(poly)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(at, py(values[self.index, k])), 3., 3.)
        p.restore()

    def _nearest(self, pos):
        x, _, (x0, x1), _, _ = self.trace
        clip = self.plot_rect()
        target = x0 + (pos.x() - clip.left()) / clip.width() * (x1 - x0)
        j = int(np.clip(np.searchsorted(x, target), 0, len(x) - 1))
        return j - 1 if j and abs(x[j - 1] - target) < abs(x[j] - target) else j

    def mousePressEvent(self, e):
        if self.trace is None or not self.plot_rect().contains(e.position()):
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self.scrubbing = True
            self.seek.emit(self._nearest(e.position()))
        elif e.button() == Qt.MouseButton.RightButton:
            self.drag = e.position()
            self.right_drag_reference = self.trace[2:4]

    def mouseMoveEvent(self, e):
        if self.trace is None:
            return
        if self.scrubbing:
            self.seek.emit(self._nearest(e.position()))
        elif self.drag is not None:
            (x0, x1), (y0, y1) = self.right_drag_reference
            area = self.plot_rect()
            delta = e.position() - self.drag
            dx, dy = delta.x() * (x1 - x0) / area.width(), delta.y() * (y1 - y0) / area.height()
            self.x_view, self.y_view = (x0 - dx, x1 - dx), (y0 + dy, y1 + dy)
            self.update()
        elif self.plot_rect().contains(e.position()):
            j = self._nearest(e.position())
            _, names, _, _ = GROUPS[self.group]
            text = "\n".join(f"{names[k]}: {self.trace[1][j, k]:.5g}" for k in self.selected)
            if text:
                QToolTip.showText(e.globalPosition().toPoint(), f"第 {j+1} 帧 · {self.episode.elapsed[j]:.3f} s\n{text}", self)

    def mouseReleaseEvent(self, _event):
        self.drag = None
        self.scrubbing = False

    def mouseDoubleClickEvent(self, _event):
        self.reset()

    def wheelEvent(self, e):
        if self.trace is None:
            return
        area = self.plot_rect()
        factor = 1.25 ** (-e.angleDelta().y() / 120)
        (_, _, xr, yr, _) = self.trace
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            low, high = yr
            f = (area.bottom() - e.position().y()) / area.height()
            if (high - low) * factor >= 1e-10:
                anchor = low + (high - low) * f
                self.y_view = (anchor + (low - anchor) * factor, anchor + (high - anchor) * factor)
        else:
            low, high = xr
            f = (e.position().x() - area.left()) / area.width()
            if (high - low) * factor >= 1e-10:
                anchor = low + (high - low) * f
                self.x_view = (anchor + (low - anchor) * factor, anchor + (high - anchor) * factor)
        self.update()
        e.accept()


def _button(layout, text, action, tip=None):
    button = QPushButton(text)
    button.setObjectName("compact")
    button.clicked.connect(action)
    if tip:
        button.setToolTip(tip)
    layout.addWidget(button)
    return button


def _combo(layout, entries, label):
    box = QComboBox()
    box.setAccessibleName(label)
    for text, data in entries:
        box.addItem(text, data)
    layout.addWidget(box)
    return box


class EpisodeReplay(QWidget):
    """Shared replay with independent view controls and the same sample cursor throughout."""
    def __init__(self, parent=None, *, adaptive=False):
        super().__init__(parent)
        from PySide6.QtWidgets import QDoubleSpinBox, QGridLayout

        self.adaptive = adaptive
        self.data = self.episode = None
        self.index = self.origin = 0
        self.view3d = self.container3d = None
        self.gl_failed = False
        self.bounds = (0, 0)
        self.axis_scale = 1
        self.active_channels = [set(range(len(row[1]))) for row in GROUPS]
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.info = QLabel()
        self.info.setObjectName("muted")
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.box.addWidget(self.info)

        chooser = QHBoxLayout()
        self.box.addLayout(chooser)
        chooser.addWidget(QLabel("回合"))
        self.episodes = _combo(chooser, (), "选择回放回合")
        self.episodes.currentIndexChanged.connect(self._select_episode)
        chooser.addStretch()
        self.axes = _combo(chooser, (("记录时间（s）", False), ("逐帧序号", True)), "选择时间轴")
        self.axes.currentIndexChanged.connect(self._axis_changed)
        self.speed = _combo(chooser, tuple((f"{v:g}×", v) for v in (.25, .5, 1, 1.5, 2, 3, 4, 8)), "播放速度")
        self.speed.setCurrentIndex(self.speed.findData(1))
        self.speed.currentIndexChanged.connect(self._speed_changed)
        self.skip = QCheckBox("播放时跳过长空档")
        self.skip.setChecked(True)
        self.skip.setToolTip("只缩短播放等待，不修改记录时间。")
        chooser.addWidget(self.skip)
        self.skip.toggled.connect(self._play_clock_changed)

        splitter = self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.box.addWidget(splitter, 1)
        side = QWidget()
        left = QVBoxLayout(side)
        left.setContentsMargins(0, 0, 0, 0)
        view_header = QHBoxLayout()
        left.addLayout(view_header)
        view_header.addWidget(QLabel("视图"))
        self.view_choice = _combo(view_header,
                                  (("三维仿真", "3d"), ("顶视轨迹", "2d")), "选择回看视图")
        self.view_choice.setCurrentIndex(1)
        self.view_choice.currentIndexChanged.connect(self._switch_view)
        view_header.addStretch()
        self.view_stack = QStackedWidget()
        left.addWidget(self.view_stack, 1)
        reconstructed = QWidget()
        view_3d = QVBoxLayout(reconstructed)
        view_3d.setContentsMargins(0, 0, 0, 0)
        self.gl_stage = QWidget()
        self.gl_stage.setMinimumHeight(184)
        self.gl_layout = QVBoxLayout(self.gl_stage)
        self.gl_layout.setContentsMargins(0, 0, 0, 0)
        view_3d.addWidget(self.gl_stage, 1)
        camera = QHBoxLayout()
        view_3d.addLayout(camera)
        hint = QLabel("中键环绕 · 滚轮缩放")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        camera.addWidget(hint, 1)
        _button(camera, "复位视角", self._reset_camera, "Home")
        self.view_stack.addWidget(reconstructed)

        top = QWidget()
        map_layout = QVBoxLayout(top)
        map_layout.setContentsMargins(0, 0, 0, 0)
        self.map = ReplayMap()
        if adaptive:
            self.map.setMinimumSize(220, 165)
        map_layout.addWidget(self.map, 1)
        map_buttons = QHBoxLayout()
        map_layout.addLayout(map_buttons)
        for i, name in enumerate(("底盘", "方块")):
            flag = QCheckBox(name)
            flag.setChecked(True)
            flag.toggled.connect(lambda value, j=i: self._visible_path(j, value))
            map_buttons.addWidget(flag)
        map_buttons.addStretch()
        _button(map_buttons, "复位顶视", self.map.reset)
        self.view_stack.addWidget(top)
        self.view_stack.setCurrentIndex(1)
        splitter.addWidget(side)

        right = QWidget()
        curves = QVBoxLayout(right)
        curves.setContentsMargins(0, 0, 0, 0)
        filter_box = QHBoxLayout()
        curves.addLayout(filter_box)
        self.groups = _combo(filter_box, tuple((name, k) for k, (name, *_) in enumerate(GROUPS)), "信号类别")
        self.groups.currentIndexChanged.connect(self._set_group)
        _button(filter_box, "全选", lambda: self._select_channels(True))
        _button(filter_box, "取消全选", lambda: self._select_channels(False))
        filter_box.addStretch()
        _button(filter_box, "复位曲线", lambda: self.plot.reset())
        self.key_box = QGridLayout()
        curves.addLayout(self.key_box)
        self.plot = ReplayPlot()
        if adaptive:
            self.plot.setMinimumSize(330, 166)
        self.plot.seek.connect(self.seek)
        curves.addWidget(self.plot, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 2)
        splitter.setStretchFactor(1, 3)
        self.signals = QLabel()
        self.signals.setTextFormat(Qt.TextFormat.PlainText)
        self.signals.setWordWrap(True)
        self.signals.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.box.addWidget(self.signals)

        self.timeline_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        if self.adaptive:
            self.box.insertLayout(2, self.timeline_layout)
        else:
            self.box.addLayout(self.timeline_layout)
        timeline = QHBoxLayout()
        scrub = QHBoxLayout()
        self.timeline_layout.addLayout(timeline)
        self.timeline_layout.addLayout(scrub, 1)
        self.home_button = _button(timeline, "首帧", lambda: self.seek(0))
        self.prev_button = _button(timeline, "上一帧", lambda: self.step(-1), "Ctrl+←")
        self.play = _button(timeline, "播放", self.toggle, "Ctrl+空格")
        self.next_button = _button(timeline, "下一帧", lambda: self.step(1), "Ctrl+→")
        self.end_button = _button(timeline, "末帧", lambda: self.seek(self.count - 1))
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setAccessibleName("回放位置")
        self.slider.sliderPressed.connect(self.stop)
        self.slider.valueChanged.connect(self._slider_changed)
        scrub.addWidget(self.slider, 1)
        self.position = QLabel()
        self.position.setObjectName("muted")
        scrub.addWidget(self.position)
        self.jump = QDoubleSpinBox()
        self.jump.setAccessibleName("跳转至时间或帧")
        self.jump.setKeyboardTracking(False)
        self.jump.editingFinished.connect(self._jump)
        scrub.addWidget(self.jump)

        loops = QHBoxLayout()
        if adaptive:
            loop_options = QWidget()
            loop_options.setLayout(loops)
            loops.setContentsMargins(0, 0, 0, 0)
            loop_options.hide()
            toggle = _button(self.box, "循环与区间", lambda opened: loop_options.setVisible(opened))
            toggle.setCheckable(True)
            toggle.setObjectName("compact")
            self.box.addWidget(loop_options)
        else:
            self.box.addLayout(loops)
        loops.addWidget(QLabel("循环"))
        self.loop = _combo(loops, (("关闭", "off"), ("全回合", "all"), ("选定片段", "range")), "循环方式")
        self.loop.currentIndexChanged.connect(self._play_clock_changed)
        self.in_point = _button(loops, "设为起点", lambda: self._set_bound(0))
        self.out_point = _button(loops, "设为终点", lambda: self._set_bound(1))
        _button(loops, "清除循环范围", self._clear_range)
        self.loop_note = QLabel()
        self.loop_note.setObjectName("muted")
        loops.addWidget(self.loop_note, 1)

        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(20)
        self.clock = QElapsedTimer()
        self.timer.timeout.connect(self.tick)
        self._shortcuts = []
        for keys, action in (("Ctrl+Space", self.toggle), ("Ctrl+Left", lambda: self.step(-1)),
                             ("Ctrl+Right", lambda: self.step(1))):
            key = QShortcut(QKeySequence(keys), self)
            key.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            key.activated.connect(action)
            self._shortcuts.append(key)
        self._set_group(0)
        self.clear()

    @property
    def count(self):
        return len(self.episode.elapsed) if self.episode is not None else 0

    def load(self, data):
        if not isinstance(data, ReplayData) or not data.episodes:
            raise ValueError("没有可回看的有效回合。")
        self.stop()
        self._dispose_3d()
        self.data = data
        self.gl_failed = False
        self._choose_3d(data.pose is not None)
        self.episodes.blockSignals(True)
        self.episodes.clear()
        for i, episode in enumerate(data.episodes, 1):
            self.episodes.addItem(f"第 {i} 段（原编号 {episode.key}）", i - 1)
        self.episodes.setCurrentIndex(0)
        self.episodes.blockSignals(False)
        self._select_episode(0)

    def clear(self):
        self.stop()
        self._dispose_3d()
        self.data = self.episode = None
        self.gl_failed = False
        self._choose_3d(False)
        self.play_axis = np.empty(0)
        self.index = 0
        self.map.set_episode(None)
        self.plot.set_episode(None)
        self.episodes.blockSignals(True)
        self.episodes.clear()
        self.episodes.blockSignals(False)
        self.info.setText("选择轨迹后显示回看。")
        self.position.clear()
        self.signals.clear()
        self.loop_note.clear()
        self.setEnabled(False)

    def _select_episode(self, i):
        if self.data is None or not 0 <= i < len(self.data.episodes):
            return
        self.stop()
        self.setEnabled(True)
        self.episode = self.data.episodes[i]
        self.episodes.setEnabled(len(self.data.episodes) > 1)
        self.index = 0
        self.bounds = (0, self.count - 1)
        self.map.set_episode(self.episode)
        self.plot.set_episode(self.episode)
        self._axis_changed()
        self._show_bounds()
        self._update_info()
        self._reframe(0)

    def _update_info(self):
        if self.episode is None:
            return
        tool = "刚性推板" if self.data.tool == "plate" else tool_label(self.data.tool)
        tag = "记录轨迹" if self.data.recorded else "策略闭环仿真轨迹"
        gaps = int(gap_mask(self.episode.elapsed)[0].sum())
        if self.gl_failed:
            status = "三维视口未能启动，仍可看顶视轨迹和曲线。"
        elif self.data.pose_error:
            status = "三维姿态或场景校验失败，仍可看顶视轨迹和曲线。"
        elif self.data.pose is None:
            status = "此记录没有完整三维姿态，保留顶视轨迹和曲线。"
        elif self._uses_cpu_view():
            status = "CPU 三维使用归档姿态，播放可能跳帧，暂停后对齐所选帧；不重新运行仿真。"
        else:
            status = "同一帧同步三维姿态、顶视和曲线；不重新运行仿真。"
        self.info.setText(f"{tag} · {tool} · {self.count} 帧"
                          + (f" · {gaps} 处明显采样空档（黄色虚线）" if gaps else "")
                          + f"｜{status}")

    def _uses_cpu_view(self):
        from desktop_render_backend import renderer_status
        if self.view3d is not None:
            return getattr(self.view3d, 'wsl_cpu_view', False)
        return renderer_status().get('launch') == 'cpu'

    def _present_3d(self, index):
        if self.view3d is None:
            return
        if self._uses_cpu_view():
            self.view3d.present(index, playing=self.timer.isActive())
        else:
            self.view3d.present(index)

    def _choose_3d(self, enabled):
        option = self.view_choice.model().item(0)
        option.setEnabled(enabled)
        index = 0 if enabled else 1
        if self.view_choice.currentIndex() == index:
            self._switch_view(index)
        else:
            self.view_choice.setCurrentIndex(index)

    def _switch_view(self, index):
        self.view_stack.setCurrentIndex(index)
        if index == 0:
            if self.view3d is not None:
                self._present_3d(self.index)
            else:
                QTimer.singleShot(0, self, self._mount_3d)

    def _mount_3d(self):
        if (not self.isVisible() or self.view_choice.currentData() != "3d" or self.gl_failed
                or self.data is None or self.data.pose is None or self.view3d is not None):
            return
        view = None
        try:
            from desktop_render_backend import renderer_status
            if renderer_status().get('launch') == 'cpu':
                from desktop_cpu_view import CpuReplayViewport
                view = CpuReplayViewport(self.data.pose)
            else:
                from desktop_replay3d import ReplayViewport
                view = ReplayViewport(self.data.pose)
            self.view3d = view
            view.failed_render.connect(lambda: self._gl_error(view), Qt.ConnectionType.QueuedConnection)
            self.container3d = view.make_container()
            self.gl_layout.addWidget(self.container3d)
            self._present_3d(self.index)
            self._update_info()
        except Exception:
            if view is not None and self.container3d is None:
                view.dispose()
                view.deleteLater()
                self.view3d = None
            self._gl_error()

    def _gl_error(self, origin=None):
        if origin is not None and origin is not self.view3d:
            return
        self.gl_failed = True
        if self._uses_cpu_view():
            from desktop_render_backend import record_context_failure
            record_context_failure()
        self._dispose_3d()
        self._choose_3d(False)
        self._update_info()

    def _reset_camera(self):
        if self.view3d is not None:
            self.view3d.reset_camera()

    def _dispose_3d(self):
        view, container = self.view3d, self.container3d
        self.view3d = self.container3d = None
        if view is not None:
            view.dispose()
        if container is not None:
            self.gl_layout.removeWidget(container)
            container.hide()
            container.deleteLater()

    def _axis_changed(self, _value=None):
        if self.episode is None:
            return
        self.stop()
        self.frame_axis = bool(self.axes.currentData())
        elapsed = self.episode.elapsed
        self.axis_scale = max(1, min(1_000_000, round(float(elapsed[-1]) * 1000)))
        self.slider.blockSignals(True)
        self.slider.setRange(0, self.count - 1 if self.frame_axis else self.axis_scale)
        self.slider.blockSignals(False)
        self.jump.setDecimals(0 if self.frame_axis else 3)
        self.jump.setRange(1 if self.frame_axis else 0, self.count if self.frame_axis else float(elapsed[-1]))
        self.jump.setSuffix(" 帧" if self.frame_axis else " s")
        self.jump.setSingleStep(1 if self.frame_axis else .10)
        self.plot.frame_axis = self.frame_axis
        self.plot.reset()
        self._play_clock_changed()
        self._reframe(self.index)

    def _visible_path(self, path, visible):
        self.map.visible_paths[path] = visible
        self.map.update()

    def _select_channels(self, flag):
        group = self.groups.currentIndex()
        self.active_channels[group] = set(range(len(GROUPS[group][1]))) if flag else set()
        self._set_group(group)

    def _set_group(self, group):
        if not 0 <= group < len(GROUPS):
            return
        while self.key_box.count():
            item = self.key_box.takeAt(0).widget()
            item.hide()
            item.deleteLater()
        for k, name in enumerate(GROUPS[group][1]):
            box = QCheckBox(name)
            box.setChecked(k in self.active_channels[group])
            box.setStyleSheet(f"color:{COLORS[k]}")
            box.setAccessibleName("显示 " + name)
            box.toggled.connect(lambda value, col=k: self._channel(col, value))
            self.key_box.addWidget(box, k // 3, k % 3)
        self.plot.set_group(group, sorted(self.active_channels[group]))
        if self.episode is not None:
            self._reframe(self.index)

    def _channel(self, col, flag):
        group = self.groups.currentIndex()
        channels = self.active_channels[group]
        channels.add(col) if flag else channels.discard(col)
        self.plot.set_group(group, sorted(channels))
        if self.episode is not None:
            self._reframe(self.index)

    def _from_time(self, value):
        ts = self.episode.elapsed
        i = int(np.clip(np.searchsorted(ts, value, side="left"), 0, self.count - 1))
        return i - 1 if i and abs(value - ts[i-1]) < abs(ts[i] - value) else i

    def _slider_changed(self, pos):
        if self.episode is not None:
            i = pos if self.frame_axis else self._from_time(pos / self.axis_scale * self.episode.elapsed[-1])
            self.seek(i)

    def _jump(self):
        if self.episode is not None:
            chosen = self.jump.value()
            self.seek(int(chosen) - 1 if self.frame_axis else self._from_time(chosen))

    def seek(self, index):
        self.stop()
        self._reframe(index)

    def step(self, amount):
        self.seek(self.index + amount)

    def _reframe(self, index):
        if self.episode is None:
            return
        i = int(np.clip(index, 0, self.count - 1))
        self.index = self.map.index = self.plot.index = i
        self.map.update()
        self.plot.update()
        if self.view3d is not None and self.view_choice.currentData() == "3d":
            self._present_3d(i)
        elapsed = self.episode.elapsed
        pos = i if self.frame_axis else round(self.axis_scale * elapsed[i] / elapsed[-1]) if elapsed[-1] else 0
        self.slider.blockSignals(True)
        self.slider.setValue(pos)
        self.slider.blockSignals(False)
        if not self.jump.hasFocus():
            self.jump.blockSignals(True)
            self.jump.setValue(i + 1 if self.frame_axis else float(elapsed[i]))
            self.jump.blockSignals(False)
        self.position.setText(f"{i+1}/{self.count} 帧 · {elapsed[i]:.3f}/{elapsed[-1]:.3f} s")
        state = self.episode.states[i]
        delta = (state[9:12] - self.episode.states[0, 9:12]) * 1000
        self.signals.setText(
            f"底盘 X {state[6]:.3f} m，Y {state[7]:.3f} m，航向 {np.degrees(state[8]):.1f}°"
            f" ｜ 方块位移 X {delta[0]:+.1f}，Y {delta[1]:+.1f}，Z {delta[2]:+.1f} mm"
            + self._group_readout(i))
        self.play.setEnabled(self.count > 1)
        self.prev_button.setEnabled(i > 0)
        self.next_button.setEnabled(i < self.count - 1)
        self.slider.setEnabled(self.count > 1 and (self.frame_axis or float(elapsed[-1]) > 0))

    def _group_readout(self, i):
        group = self.groups.currentIndex()
        _, names, lo, hi = GROUPS[group]
        values = (self.episode.actions if group == 3 else self.episode.states)[i, lo:hi]
        return "\n" + " · ".join(f"{names[k]} {values[k]:.4g}" for k in sorted(self.active_channels[group]))

    def _set_bound(self, which):
        if self.episode is None:
            return
        self.stop()
        a, b = self.bounds
        self.bounds = (self.index, max(self.index, b)) if which == 0 else (min(a, self.index), self.index)
        self.loop.setCurrentIndex(self.loop.findData("range"))
        self._show_bounds()

    def _clear_range(self):
        self.stop()
        self.bounds = (0, max(0, self.count - 1))
        if self.loop.currentData() == "range":
            self.loop.setCurrentIndex(self.loop.findData("off"))
        self._show_bounds()

    def _show_bounds(self):
        if self.episode is None:
            return
        a, b = self.bounds
        self.loop_note.setText(f"片段：第 {a+1}–{b+1} 帧 · {self.episode.elapsed[a]:.3f}–{self.episode.elapsed[b]:.3f} s")

    def _speed_changed(self, _value):
        if self.timer.isActive():
            self.origin = self.play_axis[self.index]
            self.clock.restart()

    def _play_clock_changed(self, _value=None):
        if self.episode is not None:
            self.stop()
            self.play_axis = playback_times(self.episode.elapsed, frame_axis=self.frame_axis, skip_gaps=self.skip.isChecked())

    def toggle(self):
        if self.timer.isActive():
            self.stop()
            return
        if self.count < 2:
            return
        start, end = self.bounds if self.loop.currentData() == "range" else (0, self.count - 1)
        if start == end:
            self._reframe(start)
            return
        if not start <= self.index < end:
            self._reframe(start)
        self.origin = self.play_axis[self.index]
        self.clock.start()
        self.timer.start()
        self.play.setText("暂停")

    def tick(self):
        if self.episode is None:
            return
        loop = self.loop.currentData()
        a, b = self.bounds if loop == "range" else (0, self.count - 1)
        elapsed = self.origin + self.clock.elapsed() / 1000 * float(self.speed.currentData())
        ticks = self.play_axis
        if elapsed >= ticks[b]:
            if loop == "off":
                self._reframe(b)
                self.stop()
                return
            # Hold the inclusive selection's last sample for one recorded
            # interval; wrapping at its timestamp would never show that frame.
            tail = (ticks[b + 1] - ticks[b]) if b + 1 < len(ticks) else 0.
            if tail <= 0:
                _, tail = gap_mask(self.episode.elapsed)
            duration = ticks[b] - ticks[a] + tail
            if elapsed < ticks[a] + duration:
                self._reframe(b)
                return
            elapsed = ticks[a] + (elapsed - ticks[a]) % duration
        frame = int(np.searchsorted(ticks, elapsed, side="right")) - 1
        self._reframe(max(a, min(b, frame)))

    def stop(self):
        self.timer.stop()
        self.play.setText("播放")
        if self.view3d is not None and self._uses_cpu_view():
            self._present_3d(self.index)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.adaptive and hasattr(self, "timeline_layout"):
            tight = event.size().width() < 725
            self.timeline_layout.setDirection(QBoxLayout.Direction.TopToBottom if tight
                                              else QBoxLayout.Direction.LeftToRight)
            stack = event.size().width() < 645
            if stack != (self.splitter.orientation() == Qt.Orientation.Vertical):
                self.splitter.setOrientation(Qt.Orientation.Vertical if stack else Qt.Orientation.Horizontal)

    def showEvent(self, event):
        super().showEvent(event)
        if self.view_choice.currentData() == "3d":
            QTimer.singleShot(0, self, self._mount_3d)

    def hideEvent(self, event):
        self.stop()
        self._dispose_3d()
        super().hideEvent(event)
