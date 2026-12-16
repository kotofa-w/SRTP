"""Native review of recorded trajectories and local experiment exports."""

from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QScrollArea, QTableWidget, QToolButton, QVBoxLayout, QWidget,
)

from desktop_replay import EpisodeReplay, load_record_replay
from experiment_desk_review import tool_label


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


def _capture_replay(desk, key):
    data = load_record_replay(desk, desk.review.capture(key))
    if len(data.episodes) != 1:
        raise ValueError("单窗采集回看必须是一段完整回合。")
    return data


def _trajectory(desk, key):
    """Compatibility helper used by existing offline review checks."""
    episode = _capture_replay(desk, key).episodes[0]
    return episode.states, episode.actions, episode.elapsed


class ReviewPage(QWidget):
    def __init__(self, desk, submit):
        super().__init__()
        self.desk, self.submit = desk, submit
        self.sessions, self.records, self.checks = {}, [], {}
        self.busy = False
        self.replay_id = self.requested = None
        self.replay_request = 0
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
        self.custom = _button(bar, "选择要导出的回合", self.update_selection)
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
        _button(head, "重新读取", self.reload_track, "compact")
        _button(head, "关闭回看", self.reset_track, "compact")
        self.replay = EpisodeReplay(self.preview)
        layout.addWidget(self.replay)
        self.map, self.signals, self.position = self.replay.map, self.replay.signals, self.replay.position

    @property
    def track(self):
        ep = self.replay.episode
        return (ep.states, ep.actions, ep.elapsed) if ep is not None else None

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
            replay.clicked.connect(partial(self._open_replay, key))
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
        self.custom.setText("退出回合选择" if custom else "选择要导出的回合")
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
        self.export.setText(f"导出已选回合（{selected}）" if custom else f"导出所有已保留回合（{kept}）")
        self.export.setEnabled(not self.busy and 0 < (selected if custom else kept) <= LIMIT)
        self.note.setText(f"本会话保留 {kept} 段，超过单次导出上限 {LIMIT} 段。请先选择要导出的回合。" if kept > LIMIT else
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
                text = "去训练页重试" if state in ("failed", "interrupted") else "前往训练"
                train = _button(actions, text, lambda checked=False, k=key: self.window().show_experiment(k), "compact")
                train.setEnabled(not self.busy)
                train.setStyleSheet("QPushButton:enabled{color:#b9185e; font-weight:600}")
            detail = _button(actions, "查看实验记录",
                             lambda checked=False, k=key: self.window().show_saved_record(k), "compact")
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

    def _open_replay(self, key, _checked=False):
        if hasattr(self.window(), "show_replay"):
            self.window().show_replay(key)
        else:
            self.load(key)

    def reset_track(self):
        self.replay_request += 1
        self.replay_id = None
        self.replay.clear()
        self.preview.hide()

    def reload_track(self):
        if self.replay_id is not None:
            self.load(self.replay_id, force=True)

    def load(self, key, _checked=False, *, force=False):
        if self.replay_id == key and not force and self.track is not None:
            self.scroll.ensureWidgetVisible(self.preview, 0, 12)
            return
        self.replay_request += 1
        request = self.replay_request

        def loaded(data):
            if self.replay_request != request or key not in self.checks:
                return
            self.replay_id = key
            record = next(r for r in self.records if r["id"] == key)
            self.preview_title.setText(f"回看 · {tool_label(record)} · {record['label']} · {LABELS[record['review']]}")
            self.replay.load(data)
            self.preview.show()
            QTimer.singleShot(0, self, lambda: self.scroll.ensureWidgetVisible(self.preview, 0, 12))

        self.submit(lambda: _capture_replay(self.desk, key), loaded)

    def frame(self, index):
        self.replay.seek(index)

    def stop(self):
        self.replay.stop()

    def hideEvent(self, event):
        self.replay.stop()
        self.poll.stop()
        super().hideEvent(event)
