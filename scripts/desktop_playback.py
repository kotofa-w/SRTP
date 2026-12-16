"""Read-only playback workspace. All navigation shares the experiment record identity."""
from PySide6.QtCore import QSignalBlocker, QTimer, Qt
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QMenu, QPushButton, QScrollArea,
                               QWidget)

from desktop_experiment import _label, _stack
from desktop_experiment_state import replay_products
from desktop_replay import EpisodeReplay, load_record_replay


TRACK = "trajectory"
TRIAL = "rollout_trajectory"
LABEL = {TRACK: "回放实验记录", TRIAL: "回放模型试跑"}


def replay_parts(record):
    return tuple(part for part, ready in zip((TRACK, TRIAL), replay_products(record)) if ready)


def identity(record, part):
    path = record.get(TRACK) if part == TRACK else record.get("files", {}).get(TRIAL)
    return record["id"], part, path


class PlaybackPage(QWidget):
    """Open saved trajectories without training, re-running simulation, or changing files."""

    def __init__(self, desk, submit, context, *, library_factory):
        super().__init__()
        self.desk, self.submit, self.context = desk, submit, context
        self.library_factory = library_factory
        self.loaded = self.pending = self.inflight = None
        self.current_key = None
        self.request_serial = 0
        layout = _stack(self)
        layout.addWidget(_label("回看", "pageTitle"))
        self.intro = _label("只播放已保存的实验或试跑轨迹，不启动仿真或训练。", "muted", True)
        layout.addWidget(self.intro)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)
        self.body = QWidget()
        self.scroll.setWidget(self.body)
        body = _stack(self.body)
        body.setContentsMargins(0, 0, 5, 0)
        header = QFrame()
        header.setObjectName("panel")
        body.addWidget(header)
        card = _stack(header)
        card.setContentsMargins(16, 13, 16, 13)
        self.saved_heading = _label("已保存轨迹", "heading")
        card.addWidget(self.saved_heading)
        self.record_name = _label("", "", True)
        card.addWidget(self.record_name)
        row = QHBoxLayout()
        card.addLayout(row)
        self.record_button = QPushButton("选择回看记录…")
        self.record_button.setAccessibleName("选择回看记录")
        self.record_button.clicked.connect(self._choose_record)
        row.addWidget(self.record_button)
        self.part_box = QComboBox()
        self.part_box.setAccessibleName("选择已保存的轨迹")
        self.part_box.currentIndexChanged.connect(self._part_changed)
        row.addWidget(self.part_box, 1)
        self.open_button = QPushButton()
        self.open_button.setAccessibleName("打开已保存的回放")
        self.open_button.clicked.connect(self._open_selected)
        row.addWidget(self.open_button)
        self.report_button = QPushButton("已保存的报告…")
        self.report_button.setAccessibleName("已保存的报告")
        self.report_button.setObjectName("compact")
        self.report_menu = QMenu(self.report_button)
        self.report_button.setMenu(self.report_menu)
        row.addWidget(self.report_button)
        self.detail = _label("", "muted", True)
        card.addWidget(self.detail)
        self.notice = _label("", "notice", True)
        self.notice.hide()
        card.addWidget(self.notice)
        frame = QFrame()
        self.view_frame = frame
        frame.setObjectName("panel")
        view_layout = _stack(frame)
        view_layout.setContentsMargins(9, 12, 9, 13)
        self.replay = EpisodeReplay(frame, adaptive=True)
        view_layout.addWidget(self.replay)
        self.replay.play.setObjectName("primary")
        body.addWidget(frame, 1)
        frame.hide()
        body.addStretch()
        self.context.changed.connect(self._sync)
        self._sync()

    @property
    def selected(self):
        return self.context.selected

    def refresh(self):
        self.context.refresh()

    def select_record(self, key):
        self.context.select_record(key)

    def request(self, key, *, rollout=False):
        """An explicit route to a saved file opens it paused; never starts playback."""
        self.pending = (key, TRIAL if rollout else TRACK)
        self.context.select_record(key)
        self._sync()

    def _choose_record(self):
        dialog = self.library_factory(self)
        if not dialog.catalog.matches(group=dialog.current_group, current=dialog.current,
                                      recent=dialog.recent, capability="replay"):
            dialog.nav_buttons["all"].click()
        dialog.filter_actions["capability"]["replay"].trigger()
        if dialog.exec() and dialog.selection:
            key, choice = dialog.selection
            self.pending = None
            self.context.select_record(key)
            if choice in replay_parts(self.context.current):
                self.request(key, rollout=choice == TRIAL)
            elif choice:
                self.window().open_record_product(key, choice)
            else:
                self._sync()
                if self.open_button.isEnabled():
                    self.open_button.setFocus(Qt.FocusReason.OtherFocusReason)
        dialog.deleteLater()

    def _set_accent(self, button, active):
        name = "primary" if active else "compact"
        if button.objectName() != name:
            button.setObjectName(name)
            button.style().unpolish(button)
            button.style().polish(button)

    def _sync(self):
        record = self.context.current
        key = record["id"] if record else None
        parts = replay_parts(record)
        if self.current_key != key:
            self.current_key = key
            self._clear_track()
            self.notice.hide()
        elif self.loaded and (self.loaded[1] not in parts or self.loaded != identity(record, self.loaded[1])):
            self._clear_track()
        title = (record.get("label") or key) if record else ""
        self.record_name.setText(title)
        self.record_name.setToolTip(title)
        self.record_name.setVisible(bool(record))
        self.record_button.setText("切换回看记录…" if record else "选择回看记录…")
        choice = self.part_box.currentData()
        if self.pending and self.pending[0] == key:
            choice = self.pending[1]
        with QSignalBlocker(self.part_box):
            self.part_box.clear()
            for part in parts:
                self.part_box.addItem("原始轨迹" if part == TRACK else "模型试跑轨迹", part)
            self.part_box.setCurrentIndex(max(0, self.part_box.findData(choice)))
        self.part_box.setVisible(len(parts) > 1)
        self._part_changed()
        if self.pending and self.pending[0] == key and not self.inflight:
            target = self.pending
            self.pending = None
            if target[1] in parts:
                self._load(record, target[1])
            else:
                self._message("当前记录没有这类已保存的回放。")
        elif self.pending and self.context.unavailable_record == self.pending[0]:
            self.pending = None
            self._message("该记录目前不可用，请从记录库重新选择。")
        self._show_reports(record)


    def _part_changed(self, *_):
        part = self.part_box.currentData()
        record = self.context.current
        parts = replay_parts(record)
        matching = part in parts and self.loaded == identity(record, part)
        if self.loaded and not matching:
            self._clear_track()
        self.open_button.setText(LABEL.get(part, "打开回放"))
        enabled = bool(part and not self.inflight)
        self.open_button.setEnabled(enabled)
        self.open_button.setVisible(enabled and not matching)
        self._set_accent(self.record_button, not part)
        self._set_accent(self.open_button, enabled and not matching)
        self.intro.setVisible(not matching)
        self.saved_heading.setVisible(not matching)
        # Keep the reason for a closed-loop outcome, but avoid duplicate sources
        # above the viewer when its own summary already gives the same provenance.
        self.detail.setVisible(not matching or part == TRIAL)
        if self.context.selection_pending:
            self.detail.setText("正在读取指定记录，不会自动运行或播放。")
        elif self.context.unavailable_record:
            self.detail.setText("指定记录不可用，请从记录库重新选择。")
        elif record and not parts:
            self.detail.setText("当前记录没有已保存的可回放轨迹。可在记录库切换到其他记录。")
        elif not record:
            self.detail.setText("选择一条已保存的采集、导入轨迹或模型试跑。本页不会生成新轨迹。")
        elif self.part_box.currentData() == TRIAL:
            result = ((record.get("results") or {}).get("rollout") or {}).get("auto_stop") or {}
            passed = result.get("task_passed")
            self.detail.setText("固定起点试跑：" + ("已达标" if passed is True else "未达标" if passed is False
                                                 else "达标情况未记录") + "。回放显示已保存的结果。")
        else:
            self.detail.setText("回放保留记录的时间、回合边界和曲线；有完整姿态才显示三维。")

    def _show_reports(self, record):
        self.report_menu.clear()
        for item in (record or {}).get("artifacts", []):
            url = item.get("url")
            if not url or url.rsplit("/", 1)[-1] not in {"evaluation", "rollout", "training", "import_report"}:
                continue
            if hasattr(self.window(), "open_artifact"):
                action = self.report_menu.addAction(item["label"])
                action.triggered.connect(lambda checked=False, key=record["id"], data=item:
                                         self.window().open_artifact(key, data))
        self.report_button.setVisible(bool(self.report_menu.actions()))

    def _message(self, text):
        self.notice.setText(text)
        self.notice.setVisible(bool(text))

    def _clear_track(self):
        self.request_serial += 1
        self.loaded = self.inflight = None
        self.replay.clear()
        self.view_frame.hide()

    def _open_selected(self):
        record = self.context.current
        part = self.part_box.currentData()
        if part in replay_parts(record):
            self._load(record, part)

    def _load(self, record, part):
        key = record["id"]
        target = identity(record, part)
        if self.loaded == target or self.inflight == target:
            return
        self._clear_track()
        self.inflight = target
        serial = self.request_serial
        self._message("正在读取已保存的轨迹…")
        self._part_changed()

        def work():
            try:
                return load_record_replay(self.desk, record, rollout=part == TRIAL), None
            except Exception as exc:
                return None, str(exc) or type(exc).__name__

        def loaded(result):
            if self.request_serial != serial or self.current_key != key:
                return
            self.inflight = None
            data, error = result
            if data is None:
                self._message(f"未能读取回放：{error}")
                self._part_changed()
                return
            self.loaded = target
            self._message("")
            self.replay.load(data)
            self.view_frame.show()
            self._part_changed()
            self.replay.play.setFocus(Qt.FocusReason.OtherFocusReason)
            if self.width() < 800:
                QTimer.singleShot(0, self, self._return_to_player)

        if self.submit(work, loaded) is False:
            self.inflight = None
            self._message("正在处理其他请求，请稍后再打开回放。")
            self._part_changed()

    def _return_to_player(self):
        if self.loaded and self.isVisible():
            self.scroll.verticalScrollBar().setValue(max(0, self.view_frame.y() - 8))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.loaded and event.size().width() < 800 <= event.oldSize().width():
            QTimer.singleShot(0, self, self._return_to_player)

    def hideEvent(self, event):
        self.replay.stop()
        super().hideEvent(event)
