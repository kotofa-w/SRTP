"""Native review of recorded trajectories and local experiment exports."""

from functools import partial
import json
from pathlib import Path
import sys

import numpy as np
from PySide6.QtCore import QElapsedTimer, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QScrollArea, QSlider, QTableWidget, QToolButton, QVBoxLayout, QWidget,
)


from experiment_desk_review import record_tool, tool_label

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'extension'))
from srtp_lekiwi.data import trajectory_tool
from srtp_lekiwi.tools import resolve_tool


LABELS = {"pending": "待审核", "keep": "保留", "exclude": "排除"}
SOURCES = {"scripted": "脚本轨迹", "keyboard": "键盘采集", "keyboard_browser": "网页键盘采集",
           "browser_keyboard": "网页键盘采集", "gamepad": "手柄采集", "keyboard-gamepad": "键盘＋手柄采集"}
TERMINATIONS = {"manual": "手动停止", "stop_recording": "结束并保存", "closed": "关闭仿真",
                "timeout": "达到时限", "disconnect": "连接断开", "error": "运行错误"}
STAGES = {"export": "正在导出", "evaluate": "正在评价", "train": "正在 GPU 训练"}
STATUS = {"failed": "失败", "interrupted": "已中断", "completed": "数据集已导出", "pending": "等待导出"}
LIMIT = 100


def _button(row, title, action, name=""):
    button = QPushButton(title)
    button.setObjectName(name)
    button.clicked.connect(action)
    row.addWidget(button)
    return button


def _label(row, text="", name="", stretch=0):
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(text)
    label.setObjectName(name)
    row.addWidget(label, stretch)
    return label


def _row(layout):
    row = QHBoxLayout()
    row.setSpacing(10)
    layout.addLayout(row)
    return row


class _Title(QLabel):
    """Prefer one line, while allowing a date to wrap on narrow windows."""

    def __init__(self, text):
        super().__init__()
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setText(text)
        self.setWordWrap(True)

    def sizeHint(self):
        size = super().sizeHint()
        size.setWidth(self.fontMetrics().horizontalAdvance(self.text()) + 2)
        return size


def _cell(widget):
    cell = QWidget()
    layout = QHBoxLayout(cell)
    layout.setContentsMargins(16, 0, 0, 0)
    layout.addWidget(widget)
    layout.addStretch()
    return cell


def _trajectory(desk, key):
    record = desk.review.capture(key)
    path = desk.runs / record["trajectory"]
    sidecar = path.with_suffix(".json")
    info = json.loads(sidecar.read_text(encoding="utf-8")) if sidecar.is_file() else {}
    with np.load(path, allow_pickle=False) as data:
        if trajectory_tool(info, data) != resolve_tool(record_tool(record)).to_dict():
            raise ValueError("回看轨迹与实验记录的末端配置不一致。")
        states, actions, times = (np.asarray(data[name], dtype=float)
                                  for name in ("states", "actions", "timestamps"))
        count = len(states)
        if (not count or states.shape != (count, 15) or actions.shape != (count, 9)
                or times.shape != (count,) or np.any(np.diff(times) < 0)
                or not all(np.isfinite(a).all() for a in (states, actions, times))):
            raise ValueError("回合帧数、时间戳或状态与动作数据无效。")
        if "episode_index" in data:
            episodes = data["episode_index"]
            if episodes.shape != (count,) or np.unique(episodes).size != 1:
                raise ValueError("请选择一个完整回合。")
    return states, actions, times - times[0]


class TopView(QWidget):
    """Recorded XY positions, using equal scales and world Y pointing up."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(280, 230)
        self.paths = []

    def load(self, states):
        self.paths = []
        if states is not None:
            points = states[:, [6, 7, 9, 10]].reshape(-1, 2)
            self.center = (points.max(0) + points.min(0)) / 2
            self.span = np.ptp(points, axis=0) + .32
            self.yaw = states[:, 8]
            self.paths = [states[:, 6:8], states[:, 9:11]]
            self.index = 0
        self.update()

    def paintEvent(self, event):
        if not self.paths:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = min(self.width() / self.span[0], (self.height() - 24) / self.span[1])
        for i, (path, color, name) in enumerate(zip(
                self.paths, ('#3ca0ff', '#f55a46'), ('底盘中心', '方块中心'))):
            painter.setPen(QColor(color))
            painter.drawText(12 + i * 108, 18, '●  ' + name)
            # Rerun shows the whole path with the current position superimposed.
            samples = path[::max(1, len(path) // 500)]
            xy = (np.vstack((samples, path[-1], path[self.index])) - self.center) * [scale, -scale]
            xy += [self.width() / 2, self.height() / 2 + 12]
            trail = QColor(color)
            trail.setAlpha(100)
            painter.setPen(QPen(trail, 2))
            painter.drawPolyline(QPolygonF([QPointF(x, y) for x, y in xy[:-1]]))
            painter.setPen(QPen(QColor(color), 2))
            painter.setBrush(QColor(color))
            painter.save()
            painter.translate(*xy[-1])
            radius = max(4., (.025 if i == 0 else .02) * scale)
            painter.drawEllipse(QPointF(), radius, radius)
            if i == 0:
                painter.rotate(-float(np.degrees(self.yaw[self.index])))
                tip = .12 * scale
                painter.drawLine(QPointF(), QPointF(tip, 0))
                painter.drawPolygon(QPolygonF([QPointF(tip, 0), QPointF(tip - 8, 4), QPointF(tip - 8, -4)]))
            painter.restore()
        painter.end()


class ReviewPage(QWidget):
    def __init__(self, desk, submit):
        super().__init__()
        self.desk, self.submit = desk, submit
        self.sessions, self.records, self.checks = {}, [], {}
        self.busy = False
        self.track = self.replay_id = self.requested = None
        self.history_state = None
        self.open_files = set()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.scroll)
        body = QWidget()
        self.scroll.setWidget(body)
        page = QVBoxLayout(body)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(16)
        head = _row(page)
        _label(head, "审核与导出", "pageTitle", 1)
        self.counts = _label(head, "", "muted")
        bar = _row(page)
        _label(bar, "采集会话").setStyleSheet("font-weight:600")
        self.session = QComboBox()
        self.session.setMaximumWidth(420)
        bar.addWidget(self.session, 3)
        bar.addStretch(1)
        self.custom = _button(bar, "自定义选集", self.update_selection)
        self.custom.setCheckable(True)
        self.custom.setStyleSheet("QPushButton:checked{border-color:#b9185e; color:#b9185e}")
        self.status = _label(page, "", "notice")
        self.status.hide()
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["导出选择", "回合", "时长", "审核状态", "回看"])
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setStyleSheet("""
            QHeaderView::section {background:#f0f2f5; border:0; border-bottom:1px solid #dfe2e6;
                                  padding-left:16px; font-weight:600}
            QTableWidget::item {border-bottom:1px solid #dfe2e6}
        """)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setFixedHeight(45)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(0, 96)
        page.addWidget(self.table)
        self.empty = _label(page, "此会话还没有已保存的回合。", "muted")
        footer = _row(page)
        self.note = _label(footer, "", "muted", 1)
        self.note.setWordWrap(True)
        self.select_all = _button(footer, "勾选所有保留回合", partial(self.select_kept, True), "compact")
        self.clear = _button(footer, "清空勾选", partial(self.select_kept, False), "compact")
        self.export = _button(footer, "", self.export_selected, "primary")
        self.build_preview(page)
        page.addSpacing(2)
        history_head = _row(page)
        _label(history_head, "全部导出记录", "heading", 1)
        self.total = _label(history_head, "0 条", "muted")
        self.no_exports = _label(page, "尚无批量导出记录。", "muted")
        self.history = QFrame()
        self.history.setObjectName("panel")
        page.addWidget(self.history)
        self.history_layout = QVBoxLayout(self.history)
        self.history_layout.setContentsMargins(1, 1, 1, 1)
        self.history_layout.setSpacing(0)
        page.addStretch()
        self.poll = QTimer(self)
        self.poll.setInterval(1000)
        self.poll.timeout.connect(lambda: self.submit(self.desk.review.state, self.render, quiet=True))
        self.session.currentIndexChanged.connect(self.rows)
        self.render(dict(sessions=[], exports=[], busy=False))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for column, fraction, minimum in ((2, .16, 98), (3, .19, 140), (4, .17, 92)):
            self.table.setColumnWidth(column, max(minimum, int(self.width() * fraction)))

    def build_preview(self, page):
        self.preview = QFrame()
        self.preview.setObjectName("panel")
        self.preview.hide()
        page.addWidget(self.preview)
        layout = QVBoxLayout(self.preview)
        layout.setContentsMargins(16, 12, 16, 12)
        head = _row(layout)
        self.preview_title = _label(head, "", "", 1)
        self.preview_title.setStyleSheet("font-weight:600")
        _button(head, "关闭回看", self.reset_track, "compact")
        bottom = _row(layout)
        self.map = TopView()
        bottom.addWidget(self.map, 1)
        self.signals = _label(bottom, "", "", 1)
        self.signals.setWordWrap(True)
        self.signals.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        timeline = _row(layout)
        self.play = _button(timeline, "播放", self.toggle, "compact")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        timeline.addWidget(self.slider, 1)
        self.position = _label(timeline, "", "muted")
        self.timer = QTimer(self)
        self.timer.setInterval(30)
        self.clock = QElapsedTimer()
        self.timer.timeout.connect(self.tick)
        self.slider.sliderPressed.connect(self.stop)
        self.slider.valueChanged.connect(self.frame)

    def focus_capture(self, session_id, record_id=None):
        self.requested = session_id, record_id

    def refresh(self):
        self.submit(self.desk.review.state, self.render)

    def render(self, state):
        previous = self.session.currentData()
        requested, replay = self.requested or (None, None)
        self.requested = None
        self.sessions = {s["id"]: s for s in state["sessions"]}
        self.busy = state["busy"]
        if self.busy and self.isVisible():
            self.poll.start()
        else:
            self.poll.stop()
        self.status.setText("仿真运行中，关闭仿真后可导出。" if state.get("live_busy") else
                            "后台任务进行中，可继续查看和标记回合。")
        self.status.setVisible(self.busy)
        self.session.blockSignals(True)
        self.session.clear()
        for sid, session in self.sessions.items():
            tools = " / ".join(dict.fromkeys(map(tool_label, session["records"])))
            self.session.addItem(f"{session['label']} · {tools} · {len(session['records'])} 段", sid)
        if not self.sessions:
            self.session.addItem("暂无采集会话")
        for sid in (requested, previous, state.get("closed_session_id")):
            if sid in self.sessions:
                self.session.setCurrentIndex(self.session.findData(sid))
                break
        self.session.blockSignals(False)
        if previous != self.session.currentData():
            self.rows()
        elif self.sessions.get(previous, {}).get("records", []) != self.records or not self.records:
            self.rows(preserve=True)
        else:
            self.update_selection()
        signature = state["exports"], self.busy
        if signature != self.history_state:
            self.history_state = signature
            self.render_history(state["exports"])
        if requested:
            if requested not in self.sessions or replay and replay not in self.checks:
                self.status.setText("暂时无法读取这次采集的审核列表，请重试。")
                self.status.show()
            elif replay:
                self.load(replay)
            else:
                self.scroll.verticalScrollBar().setValue(0)

    def rows(self, index=None, *, preserve=False):
        checked = set(self.selected()) if preserve else set()
        scroll = self.table.verticalScrollBar().value() if preserve else 0
        expanded = {r["id"] for i, r in enumerate(self.records) if preserve and self.table.rowHeight(i) > 67}
        self.records = self.sessions.get(self.session.currentData(), {}).get("records", [])
        if not preserve or not any(r["id"] == self.replay_id for r in self.records):
            self.reset_track()
        self.checks.clear()
        self.table.setRowCount(0)
        self.table.setRowCount(len(self.records))
        for i, record in enumerate(self.records):
            key = record["id"]
            check = self.checks[key] = QCheckBox()
            check.setAccessibleName("导出 " + record["label"])
            check.setChecked(key in checked and record["review"] == "keep")
            check.toggled.connect(self.update_selection)
            self.table.setCellWidget(i, 0, _cell(check))
            title = _Title(record["label"])
            title.setToolTip(key)
            toggle = QToolButton()
            toggle.setText("详情")
            toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            toggle.setArrowType(Qt.ArrowType.RightArrow)
            toggle.setStyleSheet("border:none; padding:2px; font-size:13px; color:#5f646c; background:transparent")
            toggle.setCheckable(True)
            cell = QWidget()
            box = QVBoxLayout(cell)
            box.setContentsMargins(16, 6, 0, 6)
            line = _row(box)
            line.addWidget(title)
            line.addWidget(toggle)
            line.addStretch()
            source, reason = record.get("source"), record.get("termination")
            frames = record.get("frames")
            info = _label(box, " · ".join([SOURCES.get(source, source or "来源未记录"),
                                           TERMINATIONS.get(reason, reason or "结束原因未记录"),
                                           f"{frames} 帧" if frames is not None else "帧数未记录"]), "muted")
            info.setWordWrap(True)
            info.hide()
            toggle.toggled.connect(partial(self.details, i, toggle, info))
            self.table.setCellWidget(i, 1, cell)
            seconds = record.get("seconds")
            duration = "未记录" if seconds is None else ("约 " if record.get("seconds_approximate") else "") + f"{seconds:.1f} 秒"
            self.table.setCellWidget(i, 2, _cell(QLabel(duration)))
            choice = QComboBox()
            choice.setAccessibleName("审核 " + record["label"])
            color = {"keep": "#14684d", "pending": "#905709", "exclude": "#202124"}[record["review"]]
            choice.setStyleSheet(f"QComboBox {{color:{color}; padding:6px 10px}}")
            choice.setFixedWidth(116)
            for value, text in LABELS.items():
                choice.addItem(text, value)
            choice.setCurrentIndex(choice.findData(record["review"]))
            choice.activated.connect(partial(self.mark, record, choice))
            self.table.setCellWidget(i, 3, _cell(choice))
            replay = QPushButton("回看")
            replay.clicked.connect(partial(self.load, key))
            self.table.setCellWidget(i, 4, _cell(replay))
            self.table.setRowHeight(i, 67)
            if key in expanded:
                toggle.setChecked(True)
            if self.replay_id == key:
                self.preview_title.setText(f"回看 · {tool_label(record)} · {record['label']} · {LABELS[record['review']]}")
        self.empty.setVisible(not self.records)
        self.table.setFixedHeight(min(460, 47 + self.table.verticalHeader().length()))
        self.table.verticalScrollBar().setValue(scroll)
        self.update_selection()

    def details(self, index, button, info, opened):
        info.setVisible(opened)
        button.setArrowType(Qt.ArrowType.DownArrow if opened else Qt.ArrowType.RightArrow)
        self.table.setRowHeight(index, 108 if opened else 67)
        self.table.setFixedHeight(min(460, 47 + self.table.verticalHeader().length()))

    def selected(self):
        return [key for key, check in self.checks.items() if check.isChecked()]

    def select_kept(self, selected):
        for record in self.records:
            check = self.checks[record["id"]]
            check.blockSignals(True)
            check.setChecked(selected and record["review"] == "keep")
            check.blockSignals(False)
        self.update_selection()

    def update_selection(self):
        custom = self.custom.isChecked()
        self.custom.setEnabled(bool(self.sessions))
        self.custom.setText("退出自定义选集" if custom else "自定义选集")
        self.table.setColumnHidden(0, not custom)
        self.select_all.setVisible(custom)
        self.clear.setVisible(custom)
        counts = {key: 0 for key in LABELS}
        selected = len(self.selected())
        for record in self.records:
            counts[record["review"]] += 1
            check = self.checks[record["id"]]
            check.setEnabled(record["review"] == "keep" and (check.isChecked() or selected < LIMIT))
        self.counts.setText(" · ".join(f"{LABELS[key]} {count}" for key, count in counts.items()))
        kept = counts["keep"]
        self.select_all.setEnabled(0 < kept <= LIMIT)
        self.clear.setEnabled(selected > 0)
        self.export.setText(f"导出已选回合（{selected}）" if custom else f"导出全部保留（{kept}）")
        self.export.setEnabled(not self.busy and 0 < (selected if custom else kept) <= LIMIT)
        self.note.setText(f"本会话保留 {kept} 段，超过单次导出上限 {LIMIT} 段。请使用自定义选集。" if kept > LIMIT else
                          "按采集顺序合并，每次最多 100 段。" if kept else "将回合标为「保留」后即可导出。")

    def mark(self, record, choice, index):
        value = choice.itemData(index)
        if value == record["review"]:
            return
        # Keep the persisted choice visible even if the worker rejects the change.
        choice.setCurrentIndex(choice.findData(record["review"]))
        key = record["id"]

        def save():
            self.desk.review.action(dict(action="mark", record_id=key, review=value))
            return self.desk.review.state()

        def marked(state):
            self.render(state)
            self.window().capture.update_mark(key, value)

        self.submit(save, marked)

    def export_selected(self):
        ids = self.selected() if self.custom.isChecked() else [r["id"] for r in self.records if r["review"] == "keep"]
        if self.busy or not 0 < len(ids) <= LIMIT:
            return
        request = dict(action="export", session_id=self.session.currentData(), record_ids=ids)

        def start():
            self.desk.review.action(request)
            return self.desk.review.state()

        def exported(state):
            self.select_kept(False)
            self.render(state)

        self.submit(start, exported)

    def train(self, key):
        def start():
            self.desk.start(dict(action="pipeline", record_id=key))
            return self.desk.review.state()

        self.submit(start, self.render)

    def render_history(self, exports):
        self.total.setText(f"{len(exports)} 条")
        self.no_exports.setVisible(not exports)
        self.history.setVisible(bool(exports))
        while self.history_layout.count():
            old = self.history_layout.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        for i, item in enumerate(exports):
            if i:
                divider = QFrame()
                divider.setFixedHeight(1)
                divider.setStyleSheet("background:#dfe2e6")
                self.history_layout.addWidget(divider)
            entry = QWidget()
            self.history_layout.addWidget(entry)
            box = QVBoxLayout(entry)
            box.setContentsMargins(16, 16, 16, 16)
            line = _row(box)
            title = _Title(item["label"])
            line.addWidget(title)
            title.setStyleSheet("font-weight:600")
            _label(line, f"{tool_label(item)} · {item['source_count']} 段", "muted")
            line.addStretch()
            state = item["status"]
            status = STATUS.get(state, state)
            color = "#5f646c"
            if state == "running":
                status = STAGES.get(item.get("stage"), "任务进行中")
                color = "#905709"
            elif state == "completed" and item["trained"]:
                status, color = "模型可下载", "#14684d"
            elif state in ("failed", "interrupted"):
                color = "#a82d29"
            state_label = _label(line, status, "muted")
            state_label.setStyleSheet(f"color:{color}")
            state_label.setMinimumWidth(108)
            buttons = QWidget()
            buttons.setMinimumWidth(310)
            line.addWidget(buttons)
            actions = QHBoxLayout(buttons)
            actions.setContentsMargins(0, 0, 0, 0)
            actions.setSpacing(8)
            actions.addStretch()
            key = item["record_id"]
            if item["dataset_ready"] and not item["trained"] and state != "running":
                text = "重试评价与训练" if state in ("failed", "interrupted") else "评价并训练"
                train = _button(actions, text, partial(self.train, key), "compact")
                train.setEnabled(not self.busy)
                train.setStyleSheet("QPushButton:enabled{color:#b9185e; font-weight:600}")
            detail = _button(actions, "查看实验记录", lambda checked=False, k=key: self.window().show_experiment(k), "compact")
            detail.setToolTip(key)
            self.build_files(box, actions, item)
            if item.get("error"):
                error = _label(box, item["error"])
                error.setWordWrap(True)
                error.setStyleSheet("color:#a82d29; font-size:13px")

    def build_files(self, box, actions, item):
        groups = {"模型与报告": [], "数据与来源": [], "运行日志": []}
        for artifact in item["artifacts"]:
            if not artifact.get("url"):
                continue
            name = artifact["url"].rsplit("/", 1)[-1]
            category = ("运行日志" if name.endswith("_log") else
                        "模型与报告" if name in ("model", "evaluation", "training", "dataset") else "数据与来源")
            groups[category].append(artifact)
        count = sum(map(len, groups.values()))
        if not count:
            return
        key = item["record_id"]
        files = QFrame()
        files.setObjectName("files")
        files.setStyleSheet("QFrame#files{background:#f7f9fc; border-radius:8px}")
        box.addWidget(files)
        columns = QHBoxLayout(files)
        columns.setContentsMargins(20, 14, 20, 14)
        for group, artifacts in groups.items():
            if not artifacts:
                continue
            column = QVBoxLayout()
            columns.addLayout(column, 1)
            _label(column, group, "muted")
            for artifact in artifacts:
                link = _button(column, artifact["label"],
                               lambda checked=False, a=artifact: self.window().open_artifact(key, a))
                link.setToolTip(artifact["path"])
                link.setStyleSheet("text-align:left; border:none; padding:3px 0; background:transparent; color:#b9185e")
            column.addStretch()

        def expand(opened):
            if opened:
                self.open_files.add(key)
            else:
                self.open_files.discard(key)
            files.setVisible(opened)
            toggle.setText(f"文件 {count}  " + ("∧" if opened else "∨"))

        toggle = _button(actions, "", expand, "compact")
        toggle.setStyleSheet("border:none; color:#b9185e; background:transparent")
        toggle.setCheckable(True)
        toggle.setChecked(key in self.open_files)
        expand(toggle.isChecked())

    def reset_track(self):
        self.stop()
        self.track = self.replay_id = None
        self.map.load(None)
        self.preview.hide()

    def load(self, key):
        def loaded(track):
            if key not in self.checks:
                return
            self.stop()
            self.replay_id = key
            record = next(r for r in self.records if r["id"] == key)
            self.preview_title.setText(f"回看 · {tool_label(record)} · {record['label']} · {LABELS[record['review']]}")
            self.replay_plate = resolve_tool(record_tool(record)).name == "plate"
            self.track = track
            self.map.load(track[0])
            self.slider.setRange(0, len(track[2]) - 1)
            self.slider.setValue(0)
            self.play.setEnabled(len(track[2]) > 1)
            self.frame(0)
            self.preview.show()
            QTimer.singleShot(0, self, lambda: self.scroll.ensureWidgetVisible(self.preview, 0, 12))

        self.submit(lambda: _trajectory(self.desk, key), loaded)

    def frame(self, index):
        if self.track is None:
            return
        states, actions, times = self.track
        self.map.index = index
        self.map.update()
        state, action = states[index], actions[index]
        delta = (state[9:12] - states[0, 9:12]) * 1000
        self.position.setText(f"{index + 1} / {len(times)} 帧    {times[index]:.2f} / {times[-1]:.2f} s")
        joints = state[:5] if self.replay_plate else state[:6]
        label = "关节（°，刚性推板）" if self.replay_plate else "关节与夹爪（°）"
        self.signals.setText(
            f"方块位移（mm）   X {delta[0]:+.1f}     Y {delta[1]:+.1f}     Z {delta[2]:+.1f}\n"
            f"底盘位置（m）   X {state[6]:.3f}     Y {state[7]:.3f}     航向 {np.degrees(state[8]):.1f}°\n"
            f"底盘指令   X {action[6]:+.3f} m/s     Y {action[7]:+.3f} m/s     转向 {action[8]:+.1f} °/s\n"
            f"{label}   " + "    ".join(f"{x:.1f}" for x in joints))

    def stop(self):
        self.timer.stop()
        self.play.setText("播放")

    def hideEvent(self, event):
        self.stop()
        self.poll.stop()
        super().hideEvent(event)

    def toggle(self):
        if self.timer.isActive():
            self.stop()
            return
        if self.slider.value() == self.slider.maximum():
            self.slider.setValue(0)
        self.origin = self.track[2][self.slider.value()]
        self.clock.start()
        self.timer.start()
        self.play.setText("暂停")

    def tick(self):
        elapsed = self.origin + self.clock.elapsed() / 1000
        index = int(np.searchsorted(self.track[2], elapsed, side="right")) - 1
        self.slider.setValue(index)
        if index == self.slider.maximum():
            self.stop()
