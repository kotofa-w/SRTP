"""User-level preferences for the native workbench; never modify an experiment."""
from dataclasses import dataclass

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)


RENDER_MODE_KEY = "workbench/render-mode"
RESTORE_RECORD_KEY = "workbench/restore-last-record"
DEFAULT_RENDER_MODE = "auto"
MODE_NAMES = {
    "auto": "自动（系统选择）",
    "rtx": "RTX 加速优先",
    "cpu": "CPU 软件渲染（WSL）",
}


@dataclass(frozen=True)
class Values:
    render_mode: str = DEFAULT_RENDER_MODE
    restore_record: bool = True


def restore_last_record(settings):
    value = settings.value(RESTORE_RECORD_KEY, True)
    return str(value).strip().casefold() not in ("0", "false", "no", "off")


class WorkbenchPreferences:
    """Use the same per-user store as the existing native record library."""

    def __init__(self, settings=None):
        self.settings = settings if settings is not None else QSettings("SRTP", "ExperimentDesk")

    def read(self):
        mode = self.settings.value(RENDER_MODE_KEY, DEFAULT_RENDER_MODE)
        mode = mode if isinstance(mode, str) and mode in MODE_NAMES else DEFAULT_RENDER_MODE
        return Values(mode, restore_last_record(self.settings))

    def write(self, values):
        if (not isinstance(values.render_mode, str) or values.render_mode not in MODE_NAMES
                or not isinstance(values.restore_record, bool)):
            raise ValueError("工作台设置值无效。")
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            raise OSError("工作台设置无法读取。")
        original = {key: self.settings.value(key) for key in (RENDER_MODE_KEY, RESTORE_RECORD_KEY)}
        self.settings.setValue(RENDER_MODE_KEY, values.render_mode)
        self.settings.setValue(RESTORE_RECORD_KEY, values.restore_record)
        self.settings.sync()
        if self.settings.status() != QSettings.Status.NoError:
            for key, value in original.items():
                if value is None:
                    self.settings.remove(key)
                else:
                    self.settings.setValue(key, value)
            self.settings.sync()
            raise OSError("工作台设置无法写入。")


def _label(text="", name="muted", *, wrap=True):
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    return label


def _card(layout, title, description):
    card = QFrame()
    card.setObjectName("panel")
    content = QVBoxLayout(card)
    content.setContentsMargins(20, 16, 20, 16)
    content.setSpacing(10)
    content.addWidget(_label(title, "heading"))
    content.addWidget(_label(description))
    layout.addWidget(card)
    return content


class SettingsPage(QWidget):
    """A native settings page; local drafts apply on the next launch only."""

    def __init__(self, prefs, run_status, busy, parent=None):
        super().__init__(parent)
        self.prefs, self.run_status, self.busy = prefs, run_status, busy
        self.saved = prefs.read()
        self.setObjectName("workbench-settings")
        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(10)
        page.addWidget(_label("工作台设置", "pageTitle"))
        page.addWidget(_label("这些偏好仅影响原生工作台。场景、末端与训练参数仍在各自页面管理。"))

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setAccessibleName("工作台设置内容")
        content = QWidget()
        content.setMaximumWidth(820)
        cards = QVBoxLayout(content)
        cards.setContentsMargins(0, 0, 6, 12)
        cards.setSpacing(14)
        scroll.setWidget(content)
        page.addWidget(scroll, 1)

        render = _card(cards, "图形渲染", "选择下次启动时的 Windows 原生三维视口偏好。"
                                          "WSL 内的物理仿真和无界面相机不受此项设置影响。")
        mode_label = _label("渲染模式", "settingLabel")
        self.mode = QComboBox()
        self.mode.setObjectName("render-mode")
        self.mode.setAccessibleName("渲染模式")
        self.mode.setMaximumWidth(400)
        mode_label.setBuddy(self.mode)
        mode_row = QHBoxLayout()
        mode_row.addWidget(mode_label)
        mode_row.addWidget(self.mode, 1)
        mode_row.addStretch(2)
        render.addLayout(mode_row)
        for key, title in MODE_NAMES.items():
            self.mode.addItem(title, key)
        self.cpu_note = _label()
        self.cpu_note.setAccessibleName("CPU 渲染支持状态")
        render.addWidget(self.cpu_note)
        self.active_request = _label()
        self.active_request.setObjectName("active-render-request")
        self.active_request.setAccessibleName("当前启动请求")
        render.addWidget(self.active_request)
        self.renderer = _label("", "status")
        self.renderer.setObjectName("status")
        self.renderer.setAccessibleName("最近检测的实际渲染器")
        render.addWidget(self.renderer)
        self.backend_notice = _label()
        render.addWidget(self.backend_notice)

        records = _card(cards, "记录库", "这只影响启动时选中哪条记录，不影响已有数据与最近记录列表。")
        self.restore = QCheckBox("启动时恢复上次选中的记录")
        self.restore.setObjectName("restore-last-record")
        self.restore.setAccessibleName("启动时恢复上次选中的记录")
        records.addWidget(self.restore)
        cards.addStretch(1)

        self.feedback = _label()
        self.feedback.setAccessibleName("保存反馈")
        self.feedback.hide()
        page.addWidget(self.feedback)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.reset = QPushButton("恢复默认")
        self.reset.setObjectName("reset-workbench-settings")
        self.apply = QPushButton("保存设置")
        self.apply.setObjectName("primary")
        self.apply.setAccessibleName("保存设置")
        buttons.addWidget(self.reset)
        buttons.addWidget(self.apply)
        page.addLayout(buttons)

        self.mode.currentIndexChanged.connect(self._draft_changed)
        self.restore.toggled.connect(self._draft_changed)
        self.apply.clicked.connect(self._save)
        self.reset.clicked.connect(self._reset)
        self._edit(self.saved)
        self.refresh()

    def _values(self):
        return Values(self.mode.currentData(), self.restore.isChecked())

    def _edit(self, values):
        mode_blocked = self.mode.blockSignals(True)
        restore_blocked = self.restore.blockSignals(True)
        try:
            self.mode.setCurrentIndex(self.mode.findData(values.render_mode))
            self.restore.setChecked(values.restore_record)
        finally:
            self.restore.blockSignals(restore_blocked)
            self.mode.blockSignals(mode_blocked)

    def _can_save(self, status):
        values = self._values()
        return (values != self.saved and not self.busy()
                and (values.render_mode != "cpu" or status.get("cpu_supported") is True
                     or self.saved.render_mode == "cpu"))

    def refresh(self):
        status = self.run_status() or {}
        cpu_supported = status.get("cpu_supported") is True
        entry = self.mode.model().item(self.mode.findData("cpu"))
        if entry.isEnabled() != cpu_supported:
            entry.setEnabled(cpu_supported)
        cpu_title = MODE_NAMES["cpu"] + ("（不可用）" if not cpu_supported else "")
        if entry.text() != cpu_title:
            entry.setText(cpu_title)
        self.cpu_note.setText("CPU 在 WSL 中渲染实际三维画面；画面更新通常慢于 RTX。需已安装 WSL 渲染依赖。"
                              if cpu_supported else "未找到 Windows 工作台的 WSL 启动入口，无法选择 CPU 三维。")
        self.cpu_note.show()
        self.active_request.setText("当前启动请求：" + MODE_NAMES.get(status.get("requested"), "未记录"))
        name = status.get("renderer")
        if status.get("error"):
            self.renderer.setText("最近检测：三维视口未初始化成功")
        else:
            self.renderer.setText("最近检测的渲染器：" + (name if isinstance(name, str) and name
                                                       else "尚未检测，打开三维视口后更新"))
        reason = status.get("reason") or ""
        if status.get("error") and not reason:
            reason = "三维视口启动失败或未就绪；可返回「采集」检查画面。"
        self.backend_notice.setText(reason)
        self.backend_notice.setVisible(bool(reason))
        self.apply.setEnabled(self._can_save(status))
        self.reset.setEnabled(not self.busy() and self._values() != Values())

    def _show_feedback(self, text):
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def _draft_changed(self, *_):
        self._show_feedback("下次启动生效；尚未保存。" if self._values() != self.saved else "")
        self.refresh()

    def _reset(self):
        if not self.busy():
            self._edit(Values())
            self._draft_changed()

    def _save(self):
        status = self.run_status() or {}
        if not self._can_save(status):
            return
        draft = self._values()
        try:
            self.prefs.write(draft)
        except (OSError, ValueError) as error:
            self._show_feedback(f"未保存：{error} 请检查设置存储权限。")
            return
        self.saved = draft
        self._show_feedback("已保存。退出并重新启动原生工作台后生效。")
        self.refresh()
