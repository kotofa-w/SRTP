"""Native live capture using the same Desk operations as the web client."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from math import hypot
from time import monotonic, time_ns
from types import SimpleNamespace
from uuid import uuid4

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter
from PySide6.QtWidgets import (QApplication, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMenu, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

from desktop_gamepad import Gamepad
from desktop_preview import Preview


class Viewport(Preview):
    """Reuse the preview renderer without benchmark input, timers or sample logs."""

    def __init__(self, worker, mode):
        self.render_error = None
        self.presented = 0
        self.last_pose = None
        super().__init__(worker.source, SimpleNamespace(
            mode=mode, live=True, input_test=False, benchmark=False, hidden=False))
        self.timer.setInterval(5)

    def initializeGL(self):
        try:
            super().initializeGL()
        except Exception as exc:
            self.render_error = str(exc)
            self.timer.stop()

    def paintGL(self):
        if self.render_error is None:
            super().paintGL()

    def keyPressEvent(self, event):
        # Escape releases control in the page filter. Never close the child
        # surface independently of its WSL session.
        event.ignore()

    def poll(self):
        if not self.isExposed():
            return
        frame = self.source.sample(0)
        if frame is not None and (self.dirty or frame[:2] != self.last_pose):
            self.pending = frame
            self.update()

    def swapped(self):
        if self.painted and self.painted != self.last_pose:
            self.last_pose = self.painted
            self.presented = monotonic()

    def dispose(self):
        self.timer.stop()
        if self.context_mj:
            self.makeCurrent()
            self.context_mj.free()
            self.context_mj = None
            self.pending = None
            self.doneCurrent()


# Keep the physical keyboard mapping aligned with experiment-desk-live.js.
KEYS = {ord(c.upper()): c for c in 'wasdzxgtyhujikolp;'}
KEYS.update({ord(c.upper()): v for c, v in zip('qeyhujik', 'zxhyjuki')})
KEYS.update({Qt.Key.Key_Shift: 'shift', Qt.Key.Key_Left: 'g', Qt.Key.Key_Right: 't',
             Qt.Key.Key_Up: 'h', Qt.Key.Key_Down: 'y'})


SCENES = {'push': '推物（80 mm 方块）', 'grasp': '夹持（30 mm 方块）'}
PROGRESS = {'save_start': '正在保存起点…', 'open': '正在启动仿真…', 'set_scene': '正在切换场景…', 'close': '正在关闭仿真…',
            'stop_recording': '正在保存…', 'pause_recording': '正在暂停…',
            'resume_recording': '正在继续录制…', 'start_and_control': '正在开录…',
            'record_next': '正在开录…', 'reset': '正在复位…'}
PHASES = {'ready': '可采集', 'recording': '正在录制', 'paused': '录制已暂停',
          'closed': '连接中断', 'saving': '正在保存'}
MESSAGES = {'open': '仿真已打开。可以先试操作，也可以开始本段录制。',
            'set_scene': '场景已切换，画面更新后可取控。',
            'acquire': '按住按键移动，松开或失焦即停轮。',
            'start_and_control': '本段正在录制，遥操作已就绪。',
            'record_next': '新一段正在录制，遥操作已就绪。',
            'pause_recording': '本段已暂停。可以继续录制，也可以结束并保存。',
            'resume_recording': '已继续录制同一回合。画面恢复更新后请手动取得控制。',
            'stop_recording': '本段已保存。可复位录下一段，或从当前位置录新一段。',
            'reset': '场景与视角已复位，画面更新后可继续录制。',
            'close': '仿真已关闭，已保存的回合可继续审核。'}


class EmptyView(QWidget):
    """Paint the V28 grid only while the native rendering surface is absent."""

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor('#dfe2e6'))
        painter.setBrush(QColor('white'))
        box = self.rect().adjusted(0, 0, -1, -1)
        painter.drawRoundedRect(box, 8, 8)
        painter.setPen(QColor(101, 120, 141, 22))
        for x in range(box.center().x() % 40, box.width(), 40):
            painter.drawLine(x, 1, x, box.height() - 1)
        for y in range(box.center().y() % 40, box.height(), 40):
            painter.drawLine(1, y, box.width() - 1, y)
        painter.setPen(QColor('#5f646c'))
        font = painter.font()
        font.setPixelSize(14)
        painter.setFont(font)
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, '打开仿真后，实时画面将在这里显示')
        painter.end()


def label(text='', style='muted', wrap=False):
    item = QLabel(text)
    item.setObjectName(style)
    item.setWordWrap(wrap)
    item.setTextFormat(Qt.TextFormat.PlainText)
    return item


def divider():
    line = QFrame()
    line.setFixedHeight(1)
    line.setStyleSheet('background:#dfe2e6')
    return line


class CapturePage(QWidget):
    control_error = Signal(str, str)
    action_error = Signal(str)
    start_renamed = Signal(str, str, str)

    def __init__(self, desk, submit, notify):
        super().__init__()
        self.desk, self.submit, self.notify = desk, submit, notify
        self.view = self.container = self.owner = self.axes = None
        self.pad = Gamepad()
        self.held = {}
        self.serial = 0
        self.next_beat = 0
        self.next_ui = 0
        self.analog = None
        self.waiting_until = 0
        self.mounted_at = 0
        self.changing = None
        self.save_failed = False
        self.saved = self.saved_session = None
        self.commands = ThreadPoolExecutor(1, thread_name_prefix='controls')
        self.control_error.connect(self.lost)
        self.action_error.connect(self.failed)
        self.buttons = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(14)
        toolbar.addWidget(label('单窗采集', 'pageTitle'))
        self.scene_name = label()
        toolbar.addWidget(self.scene_name)
        self.scene = self.button(toolbar, 'set_scene', '', 'compact')
        toolbar.addStretch()
        self.phase = label('', 'status')
        toolbar.addWidget(self.phase)
        layout.addLayout(toolbar)
        body = QHBoxLayout()
        body.setSpacing(16)
        layout.addLayout(body, 1)
        self.stage = QVBoxLayout()
        body.addLayout(self.stage, 1)
        self.placeholder = EmptyView()
        self.placeholder.setMinimumSize(245, 165)
        self.stage.addWidget(self.placeholder, 1)
        self.telemetry = label('等待仿真状态', wrap=True)
        self.stage.addWidget(self.telemetry)

        controls = QWidget()
        controls.setFixedWidth(290)
        body.addWidget(controls)
        side = QVBoxLayout(controls)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(8)
        primary = QHBoxLayout()
        side.addLayout(primary)
        for key, text in [('open', '打开单窗仿真'), ('start_and_control', '开始录制并控制'),
                          ('stop_recording', '结束并保存'), ('record_next', '复位并录下一段'),
                          ('progress', ''), ('continue', '从当前位置录新一段'),
                          ('pause_recording', '暂停录制')]:
            style = '' if key in ('continue', 'pause_recording') else 'primary'
            self.button(primary, key, text, style, 1)
        self.toggle = self.buttons['open']
        recovery = QHBoxLayout()
        side.addLayout(recovery)
        self.button(recovery, 'acquire', '取得控制', '', 4)
        self.button(recovery, 'release', '停轮并释放控制', 'danger', 5)
        self.button(side, 'reconnect', '重连画面', 'compact')
        self.control = label('', 'zone', True)
        self.control.setStyleSheet("""
            QLabel { font-size:14px; padding:8px 10px; border:2px dashed #d1d5da; border-radius:8px; }
            QLabel[armed="true"] { background:#e5f2fc; color:#184366; border:2px solid #b6d9f5; }
        """)
        side.addWidget(self.control)
        guide = QHBoxLayout()
        side.addLayout(guide)
        guide.addWidget(label('WASD 平移 · Q/E 转向\nShift 微调 · 空格停轮\n中键环绕 · 滚轮缩放 · Home 复位'), 1)
        self.button(guide, 'keymap', '键位图', 'compact')
        self.pad_status = label('', wrap=True)
        side.addWidget(self.pad_status)
        self.message = label('', 'notice', True)
        self.message.hide()
        side.addWidget(self.message)
        self.tools = QWidget()
        tools = QVBoxLayout(self.tools)
        tools.setContentsMargins(0, 4, 0, 0)
        tools.addWidget(divider())
        starts = QHBoxLayout()
        tools.addLayout(starts)
        self.start_choice = QComboBox()
        self.start_choice.setAccessibleName('录制起点')
        self.start_choice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.start_choice.setStyleSheet('QComboBox{font-size:14px; padding:5px 18px 5px 7px}')
        self.start_choice.addItem('不套用起点', None)
        starts.addWidget(self.start_choice, 1)
        self.start_editor = QLineEdit()
        self.start_editor.setAccessibleName('起点名称')
        self.start_editor.setMaxLength(32)
        self.start_editor.setStyleSheet('font-size:14px; padding:5px 7px; border-color:#4285f4')
        self.start_editor.hide()
        starts.addWidget(self.start_editor, 1)
        self.start_editor.editingFinished.connect(self.finish_start_name)
        self.start_renamed.connect(self.on_start_renamed)
        self.start_menu = QMenu(self)
        self.rename_action = self.start_menu.addAction('重命名', self.rename_selected_start)
        self.button(starts, 'save_start', '保存起点', 'compact')
        self.buttons['save_start'].setToolTip('释放控制并保存当前机器人和方块姿态，后续从静止开始。')
        row = QHBoxLayout()
        tools.addLayout(row)
        self.button(row, 'reset', '仅复位', 'compact', 4)
        self.button(row, 'close', '关闭仿真', 'compact', 5)
        side.addWidget(self.tools)
        side.addStretch()

        self.receipt_box = QWidget()
        receipt = QVBoxLayout(self.receipt_box)
        receipt.setContentsMargins(0, 0, 0, 0)
        receipt.setSpacing(6)
        receipt.addWidget(divider())
        summary = QHBoxLayout()
        summary.addWidget(label('最新回执', 'heading'))
        self.receipt = label('', 'receipt', True)
        summary.addWidget(self.receipt, 1)
        receipt.addLayout(summary)
        actions = QHBoxLayout()
        receipt.addLayout(actions)
        for key, text in [('keep', '保留'), ('exclude', '排除'), ('retry', '排除并重录'),
                          ('replay', '回看'), ('review_session', '查看本次已保存回合')]:
            self.button(actions, key, text, 'compact')
        actions.addStretch()
        self.receipt_box.hide()
        layout.addWidget(self.receipt_box)
        QApplication.instance().installEventFilter(self)
        self.tick = QTimer(self, timerType=Qt.TimerType.PreciseTimer)
        self.tick.timeout.connect(self.poll)
        self.tick.start(16)
        self.start_choice.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def button(self, row, key, text, style, stretch=0):
        btn = self.buttons[key] = QPushButton(text)
        btn.setObjectName(style)
        if stretch and style != 'compact':
            btn.setMinimumHeight(44)
            btn.setStyleSheet('padding-left:4px; padding-right:4px')
        btn.clicked.connect(lambda checked=False: self.action(key))
        row.addWidget(btn, stretch)
        return btn

    def using_plate(self):
        return self.desk.live_mode == 'push' and getattr(self.desk, 'push_tool', 'claw') == 'plate'

    def scene_label(self, mode):
        if mode == 'push':
            tool = '推板' if getattr(self.desk, 'push_tool', 'claw') == 'plate' else '夹爪'
            return f'{tool} · {SCENES[mode]}'
        return SCENES[mode]

    def fresh(self):
        return bool(self.view and monotonic() - self.view.presented < .25
                    and self.view.last_pose and self.view.last_pose[0] >= self.view.source.generation)

    def inform(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def load_starts(self, selected=None):
        self.start_choice.blockSignals(True)
        self.start_choice.clear()
        self.start_choice.addItem('不套用起点', None)
        for key in getattr(self.desk.live, 'starts', ()):
            try:
                stamp = datetime.strptime(key[:22], '%Y%m%d-%H%M%S-%f')
            except ValueError:
                continue
            self.start_choice.addItem('', key)
            self.set_start_label(self.start_choice.count() - 1, stamp)
        self.start_choice.setCurrentIndex(max(0, self.start_choice.findData(selected)))
        self.start_choice.blockSignals(False)

    def set_start_label(self, row, stamp):
        choice = self.start_choice
        label = self.desk.live.start_names.get(choice.itemData(row)) or stamp.strftime('%m-%d %H:%M:%S')
        choice.setItemText(row, label)
        choice.setItemData(row, f'{label}\n保存时间  {stamp:%Y-%m-%d %H:%M:%S} (UTC+8)\n'
                           f'场景  {self.scene_label(self.desk.live_mode)}', Qt.ItemDataRole.ToolTipRole)

    def rename_selected_start(self):
        row = self.start_choice.findData(self.rename_action.data())
        if row > 0 and self.start_choice.isEnabled():
            self.start_choice.setCurrentIndex(row)
            self.edit_start_name()

    def edit_start_name(self):
        choice = self.start_choice
        if not choice.currentData() or self.changing or self.desk.live_capture:
            return
        self.release()
        self.start_editor.setText(choice.currentText())
        choice.hide()
        self.start_editor.show()
        self.start_editor.setFocus()
        self.start_editor.selectAll()

    def finish_start_name(self, cancel=False):
        editor = self.start_editor
        if editor.isHidden():
            return
        choice = self.start_choice
        label = editor.text().strip()
        editor.hide()
        choice.show()
        worker = self.desk.live
        key = choice.currentData()
        if cancel or not worker or not key or label == choice.currentText() or (
                not label and not worker.start_names.get(key)):
            return

        # The next capture action waits for queued commands, including this rename.
        def rename():
            try:
                self.desk.live_action(dict(action='rename_start', session_id=worker.id,
                                           start_id=key, name=label))
            except Exception as exc:
                self.start_renamed.emit(worker.id, key, str(exc))
            else:
                self.start_renamed.emit(worker.id, key, '')
        self.commands.submit(rename)

    def on_start_renamed(self, session, key, error):
        if not self.desk.live or self.desk.live.id != session:
            return
        if error:
            self.notify(f'起点改名失败 · {error}')
            return
        row = self.start_choice.findData(key)
        if row > 0:
            self.set_start_label(row, datetime.strptime(key[:22], '%Y%m%d-%H%M%S-%f'))

    def refresh(self):
        worker = self.desk.live
        snapshot = worker.snapshot() if worker else {}
        state = snapshot.get('state', {})
        phase = state.get('phase')
        recording = self.desk.live_capture is not None
        paused = phase == 'paused'
        online = bool(worker and not worker.exited)
        fresh = online and self.fresh()
        available = state.get('controller') in (None, self.owner)
        ready = phase == 'ready' and fresh and available and not recording
        previous = bool(online and worker.record_id)
        progress = PROGRESS.get(self.changing) or ('正在保存…' if phase == 'saving' else '')
        waiting = phase == 'ready' and recording
        mode = self.desk.live_mode
        other = 'grasp' if mode == 'push' else 'push'
        self.scene_name.setText(self.scene_label(mode))
        self.scene.setText('切换到' + self.scene_label(other))
        self.scene.setEnabled(not recording and available and (not worker or phase == 'ready'))
        status = PHASES.get(phase, '仿真已关闭' if self.saved_session else '尚未启动')
        if waiting:
            status = '等待保存确认'
        elif phase == 'ready' and not fresh:
            status = '正在等待画面'
        self.phase.setText(progress or status)
        armed = bool(self.owner)
        if self.control.property('armed') != armed:
            self.control.setProperty('armed', armed)
            self.control.style().unpolish(self.control)
            self.control.style().polish(self.control)
        control = '控制已释放'
        if armed:
            keys = ' + '.join(QKeySequence(key).toString() if key != Qt.Key.Key_Shift else '微调'
                              for key in self.held)
            control = ('手柄控制中 · LB 使能' if self.axes is not None else
                       '键盘控制中 · ' + (keys or '等待输入')) + ' · 失焦即停轮'
        self.control.setText(control)
        if online:
            vx, vy, yaw = state.get('base_velocity') or (0, 0, 0)
            who = '本页控制' if armed else '无控制输入' if available else '控制已被占用'
            extra = ' · 仿真已暂停' if paused else '' if fresh else ' · 正在等待画面'
            separator = '\n' if self.telemetry.width() < 535 else ' · '
            self.telemetry.setText(f"仿真 {state.get('sim_time', 0):.2f} s · "
                                   f"本段 {state.get('recording_seconds', 0):.1f} s · {who}{separator}"
                                   f"{'暂停前底盘' if paused else '实测底盘'} "
                                   f"{hypot(vx, vy):.3f} m/s、{yaw:.1f} °/s{extra}")
        else:
            self.telemetry.setText('等待仿真状态')
        b = self.buttons
        main = ('progress' if progress else 'open' if not worker else 'stop_recording' if recording
                else 'record_next' if previous else 'start_and_control')
        for key in ('open', 'start_and_control', 'stop_recording', 'record_next', 'progress'):
            b[key].setVisible(key == main)
        b['progress'].setText(progress)
        b['progress'].setEnabled(False)
        b['acquire'].setEnabled(fresh and available and not armed and phase in ('ready', 'recording'))
        b['release'].setEnabled(online)
        stalled = self.view and (self.view.render_error or
                                monotonic() - max(self.mounted_at, self.view.presented) >= 8)
        b['reconnect'].setVisible(bool(online and stalled and not self.changing and not waiting
                                       and phase in ('ready', 'recording')))
        b['start_and_control'].setEnabled(ready)
        b['record_next'].setEnabled(ready and previous)
        b['continue'].setVisible(previous and not recording and not progress)
        b['continue'].setEnabled(ready)
        b['pause_recording'].setVisible(phase in ('recording', 'paused') and not progress)
        b['pause_recording'].setEnabled(available)
        b['pause_recording'].setText('继续录制' if paused else '暂停录制')
        b['stop_recording'].setText('重试保存确认' if waiting else
                                    '重试保存本段' if self.save_failed else '结束并保存')
        b['stop_recording'].setEnabled(online and (waiting or phase in ('recording', 'paused')))
        self.tools.setVisible(bool(worker and (worker.exited or not recording)))
        fixed = bool(self.start_choice.currentData())
        self.start_choice.setEnabled(ready and not self.changing)
        self.start_choice.setToolTip(self.start_choice.currentText() + '\n复位和从起点开录时恢复所选起点。「从当前位置录新一段」不使用该起点。')
        b['save_start'].setEnabled(ready and not self.changing)
        b['reset'].setText('回到起点' if fixed else '仅复位')
        b['start_and_control'].setText('从起点录制并控制' if fixed else '开始录制并控制')
        b['record_next'].setText('从起点录下一段' if fixed else '复位并录下一段')
        b['reset'].setEnabled(ready)
        b['retry'].setVisible(previous and not recording)
        b['retry'].setEnabled(ready)
        replay_label = '关闭仿真并回看' if worker else '回看'
        if b['replay'].text() != replay_label:
            b['replay'].setText(replay_label)
        for key in ('replay', 'review_session'):
            b[key].setEnabled(not recording)
            b[key].setToolTip('请先结束并保存当前回合' if recording else
                              '将关闭当前仿真并前往审核' if worker else '前往审核')
        if worker and worker.exited and not self.changing:
            self.inform(snapshot.get('error') or '仿真已结束，请关闭后重新打开。')
        elif self.view and self.view.render_error:
            self.inform('绘图初始化失败，请重连画面。' + self.view.render_error)

    def show_receipt(self, result):
        session = result.get('session') or result
        self.saved_session = session.get('id') or result.get('capture_session_id')
        captures = session.get('captures') or []
        self.saved = captures[-1] if captures else None
        self.receipt_box.setVisible(bool(self.saved))
        if self.saved:
            self.buttons['review_session'].setText(f'查看本次已保存回合（{len(captures)}）')
            self.update_mark(self.saved['id'], 'pending')

    def update_mark(self, record_id, review):
        if not self.saved or self.saved['id'] != record_id:
            return
        c = self.saved
        seconds, keys, pads = c.get('seconds'), c.get('key_events'), c.get('gamepad_events')
        details = [c['label'], f'{seconds:.1f} 秒' if seconds is not None else '时长未记录',
                   f"{c['frames']} 帧" if c.get('frames') is not None else '帧数未记录',
                   f'{keys} 次按键' if keys is not None else '按键未记录']
        if pads:
            details.append(f'{pads} 次手柄输入更新')
        elif keys == 0:
            details.append('请检查是否有有效操作')
        details.append({'keep': '已保留', 'exclude': '已排除', 'pending': '待审核'}[review])
        self.receipt.setText(' · '.join(details))
        for key in ('keep', 'exclude'):
            self.buttons[key].setEnabled(review != key)

    def review(self, name):
        self.release()
        record_id = self.saved['id']
        if name in ('keep', 'exclude'):
            req = dict(action='mark', record_id=record_id, review=name)
            self.submit(lambda: self.desk.review.action(req), lambda _: self.update_mark(record_id, name))
            return

        def navigate():
            window = self.window()
            if name == 'replay' and hasattr(window, 'show_replay'):
                window.show_replay(record_id)
            else:
                page = window.pages.widget(1)
                page.focus_capture(self.saved_session, record_id if name == 'replay' else None)
                window.select(1)
        if self.desk.live:
            self.action('close', after=navigate)
        else:
            navigate()

    def failed(self, name):
        self.changing = None
        if name == 'stop_recording':
            self.save_failed = True
            self.inform('保存未确认。请重试保存本段。')
        else:
            self.inform('操作未完成，请查看错误提示。')
        self.refresh()

    def action(self, name, after=None):
        if self.changing:
            return
        if name == 'keymap':
            from desktop_keymap import show_keymap
            self.release()
            self.inform('控制已释放。关闭键位图后请手动取得控制。' if self.view else '')
            show_keymap(self, plate=self.using_plate())
            return
        if name == 'reconnect':
            self.release()
            self.mount()
            self.inform('正在重连画面。画面恢复后请手动取得控制。')
            self.refresh()
            return
        if name in ('keep', 'exclude', 'replay', 'review_session'):
            self.review(name)
            return
        if name == 'release':
            self.release()
            self.inform('已停轮并释放控制')
            return
        worker = self.desk.live
        start_id = self.start_choice.currentData() if name in (
            'reset', 'start_and_control', 'record_next', 'retry') else None
        exclude = name == 'retry'
        if exclude:
            name = 'record_next'
        elif name == 'continue':
            name = 'start_and_control'
        if name == 'pause_recording' and worker.snapshot()['state']['phase'] == 'paused':
            name = 'resume_recording'
        take_control = name in ('acquire', 'start_and_control', 'record_next')
        if (take_control or name == 'save_start') and not self.fresh():
            self.notify('等待实时画面更新后再取控')
            return
        if name == 'close' and self.desk.live_capture and not worker.exited:
            self.notify('请先结束并保存当前回合')
            return
        self.release()
        owner = uuid4().hex
        req = dict(action=name, owner=owner, session_id=worker.id if worker else None)
        if start_id:
            req['start_id'] = start_id
        if name == 'set_scene':
            req['mode'] = 'grasp' if self.desk.live_mode == 'push' else 'push'
        elif name == 'close':
            req['require_saved'] = bool(after)
        elif name == 'record_next':
            req.update(previous_record=self.saved['id'] if exclude else worker.record_id, exclude=exclude)

        def work():
            try:
                # Wait for queued release on the desk worker, never on the GUI thread.
                self.commands.submit(lambda: None).result()
                return self.desk.live_action(req)
            except Exception:
                self.action_error.emit(name)
                raise

        def done(result):
            self.changing = None
            if name in ('open', 'close', 'stop_recording', 'start_and_control', 'record_next'):
                self.save_failed = False
            self.inform(MESSAGES.get(name, ''))
            if name in ('open', 'set_scene') and self.desk.live:
                self.load_starts()
                self.show_receipt(result)
                self.mount()
            elif name == 'save_start':
                self.load_starts(result['start_id'])
                self.edit_start_name()
            elif name == 'set_scene':
                self.inform(f'下次打开仿真：{self.scene_label(self.desk.live_mode)}。')
            elif name == 'close':
                self.detach()
                if result.get('captures') and result['captures'][-1] != self.saved:
                    self.show_receipt(result)
            elif name in ('reset', 'record_next') or start_id:
                self.view.reset_camera()
                if exclude:
                    self.update_mark(req['previous_record'], 'exclude')
            elif name == 'stop_recording':
                self.show_receipt(result)
            if take_control:
                if result['session']['state']['controller'] == owner:
                    self.owner = owner
                    self.waiting_until = monotonic() + .20 if name == 'record_next' or start_id else 0
                    self.next_beat = 0
                    self.setFocus()
                    if not self.window().isActiveWindow() or not self.isVisible():
                        self.release('窗口失焦，已释放控制')
                else:
                    self.inform('当前未持控，请重新取得控制')
            self.refresh()
            if after:
                after()

        self.changing = name
        self.refresh()
        if self.submit(work, done) is False:
            self.changing = None
            self.refresh()

    def mount(self):
        self.detach()
        view = Viewport(self.desk.live, self.desk.live_mode)
        # Create the WGL pixel format before the container inherits a raster DC.
        view.create()
        view.makeCurrent()
        view.doneCurrent()
        self.container = QWidget.createWindowContainer(view)
        self.view = view
        self.mounted_at = monotonic()
        self.placeholder.hide()
        self.stage.insertWidget(0, self.container, 1)

    def detach(self):
        if self.view:
            self.view.dispose()
            self.stage.removeWidget(self.container)
            self.container.hide()
            self.container.deleteLater()
            self.container = self.view = None
            self.placeholder.show()
            self.pad_status.clear()

    def send(self, name, **params):
        owner = self.owner
        req = dict(action=name, owner=owner, session_id=self.desk.live.id, **params)

        def work():
            if name != 'release' and self.owner != owner:
                return
            try:
                self.desk.live_action(req)
            except Exception as exc:
                self.control_error.emit(owner, str(exc))
        return self.commands.submit(work)

    def release(self, reason=''):
        if self.owner and self.desk.live:
            self.send('release')
        self.owner = self.axes = None
        self.held.clear()
        self.pad.poll(False)
        if reason:
            self.inform(reason)
        self.refresh()

    def lost(self, owner, error):
        if owner == self.owner:
            self.release('控制已释放  ·  ' + error)

    def transition(self):
        self.serial += 1
        return self.send('input', seq=self.serial, gamepad=self.axes,
                         keys=[] if self.axes is not None else sorted(set(self.held.values())),
                         expires_at_ms=time_ns() // 1_000_000 + 150)

    def poll(self):
        if not self.view or not self.isVisible() or self.changing:
            return
        now = monotonic()
        if self.owner:
            if (not self.fresh() and now >= self.waiting_until) or not self.window().isActiveWindow():
                self.release('画面停滞或窗口失焦，已撤控')
            elif now >= self.next_beat:
                self.next_beat = now + .07
                self.send('heartbeat')
        if self.owner and not self.fresh():
            return
        axes, camera, status, release = self.pad.poll(bool(self.owner))
        self.pad_status.setText(status)
        if axes is not None and self.using_plate():
            axes[5] = 0
        if self.owner and release:
            self.release('手柄已撤控')
        # Sample only the latest analog value while a previous tick awaits WSL.
        if self.owner and axes != self.axes and (
                axes is None or self.analog is None or self.analog.done()):
            self.axes = axes
            self.held.clear()
            self.analog = self.transition()
        if self.owner and any(camera):
            cam = self.view.camera
            cam.azimuth -= camera[0] * 1.6
            cam.elevation = min(-2, max(-89, cam.elevation + camera[1] * 1.2))
            self.view.dirty = True
        if now >= self.next_ui:
            self.next_ui = now + .1
            self.refresh()

    def eventFilter(self, obj, event):
        kind = event.type()
        if self.owner and kind == QEvent.Type.ApplicationDeactivate:
            self.release('窗口失焦，已释放控制')
        if not self.isVisible() or QApplication.activeModalWidget() is not None:
            return False
        if not self.start_editor.isHidden():
            if (kind == QEvent.Type.MouseButtonPress and obj != self.start_editor
                    and (isinstance(obj, QWidget) or obj == self.view)):
                self.finish_start_name()
            elif kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
                self.finish_start_name(cancel=True)
                return True
            elif kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
                return False
        if (kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease)
                and event.button() == Qt.MouseButton.RightButton
                and obj == self.start_choice.view().viewport()):
            if kind == QEvent.Type.MouseButtonRelease:
                row = self.start_choice.view().indexAt(event.position().toPoint()).row()
                if row > 0:
                    self.start_choice.hidePopup()
                    self.rename_action.setData(self.start_choice.itemData(row))
                    self.start_menu.popup(event.globalPosition().toPoint())
            return True
        if not self.view or kind not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        key = event.key()
        if key == Qt.Key.Key_Home:
            self.view.reset_camera()
            return True
        if key in (Qt.Key.Key_Space, Qt.Key.Key_Escape):
            if self.owner:
                self.release('已停轮并释放控制')
            return True
        if not self.owner:
            return False
        if kind == QEvent.Type.KeyPress and event.modifiers() & (
                Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier |
                Qt.KeyboardModifier.MetaModifier):
            return False
        if key not in KEYS:
            return False
        if self.using_plate() and KEYS[key] in ('p', ';'):
            return True
        if not event.isAutoRepeat() and self.axes is None and self.fresh():
            if kind == QEvent.Type.KeyPress:
                self.held[key] = KEYS[key]
            else:
                self.held.pop(key, None)
            self.transition()
        return True
