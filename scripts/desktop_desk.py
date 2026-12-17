"""Windows experiment desk with the V28 navigation and native MuJoCo viewport."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from pathlib import Path
from shutil import copyfileobj
import socket
import sys

from PySide6.QtCore import Qt, Signal, QSize, QTimer
from PySide6.QtGui import QColor, QPalette, QShortcut, QSurfaceFormat
from PySide6.QtWidgets import (QApplication, QBoxLayout, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from desktop_capture import CapturePage
from desktop_review import ReviewPage
from desktop_experiment import TrainingPage
from desktop_playback import PlaybackPage
from desktop_navigation import Navigation, line_icon
from desktop_settings import SettingsPage, WorkbenchPreferences
from desktop_worker import NativeWorker
from desktop_tool_context import resolve_tool, tool_names

backend = import_module('experiment-desk')

STYLE = """
QWidget { color:#202124; font:15px "Microsoft YaHei UI"; }
QWidget#shell { background:#edf3f9; }
QFrame#content { background:#f7f9fc; border:1px solid #dfe2e6; border-right:0; border-top-left-radius:14px; }
QDialog { background:#f7f9fc; }
QLabel { background:transparent; }
QLabel#brand { font-size:19px; font-weight:700; }
QLabel#logo { background:white; border:1px solid #e5dce3; border-radius:9px; }
QLabel#pageTitle { font-size:28px; font-weight:700; }
QLabel#heading { font-size:20px; font-weight:700; }
QLabel#muted, QLabel#connection { color:#5f646c; font-size:14px; }
QLabel#connection { font-size:13px; padding:15px 8px 0; border-top:1px solid #dce2e9; }
QLabel#status { color:#205683; background:#e6f2fc; border-radius:15px; padding:5px 12px; font-size:14px; }
QLabel#notice { color:#183c57; background:#e6f2fc; border:1px solid #b9daf7; border-radius:8px; padding:10px 14px; font-size:14px; }
QLabel#error { background:#fff1ef; color:#a82d29; border-radius:6px; padding:10px; }
QFrame#panel { border-radius:12px; background:white; border:1px solid #dfe2e6; }
QScrollArea { border:none; background:transparent; }
QScrollArea > QWidget > QWidget { background:transparent; }
QComboBox, QPushButton, QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit {
    border:1px solid #d1d5da; border-radius:6px; padding:8px 12px; background:white; }
QComboBox { padding-right:22px; }
QComboBox QAbstractItemView { background:white; selection-background-color:#e5e9ee; selection-color:#202124; }
QPushButton { font-weight:500; padding:9px 14px; }
QPushButton#compact { font-size:14px; padding:6px 10px; }
QPushButton:hover, QPushButton:focus { background:#f0f2f5; border-color:#b9185e; color:#b9185e; }
QPushButton#primary { background:#b9185e; border-color:#b9185e; color:white; font-weight:600; }
QPushButton#primary:hover { background:#9f134f; }
QPushButton#danger { background:#ad322d; border-color:#ad322d; color:white; font-weight:700; }
QPushButton#danger:hover { background:#a82d29; }
QPushButton:disabled, QLineEdit:disabled, QComboBox:disabled { color:#858991; border-color:#dfe2e6; }
QPushButton#primary:disabled { background:#eceef1; border-color:#dfe2e6; color:#686d76; }
QPushButton#danger:disabled { background:#fff3f2; border-color:#e2aea8; color:#a92525; }
QPushButton#nav { border:none; background:transparent; padding:10px 14px; text-align:left; font-size:16px; }
QPushButton#nav:hover, QPushButton#nav:focus { background:#e8edf3; color:#202124; }
QPushButton#nav:checked { background:#e5e9ee; font-weight:600; color:#202124; }
QPushButton#exit { font-size:14px; padding:7px 12px; }
QTableWidget, QTreeWidget { background:white; border:1px solid #dfe2e6; border-radius:10px; gridline-color:#dfe2e6;
  selection-background-color:#fde7f1; selection-color:#202124; }
QHeaderView::section { background:#f0f2f5; border:0; padding:10px; font-weight:600; }
QSlider::groove:horizontal { background:#dfe2e6; height:5px; }
QSlider::handle:horizontal { width:14px; margin:-5px 0; border-radius:7px; background:#b9185e; }
QScrollBar:vertical { background:transparent; width:10px; }
QScrollBar::handle:vertical { background:#c8d0db; min-height:32px; border-radius:5px; }
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical { height:0; }
"""

# V28 line icons, rendered at the display scale by Qt.
ICONS = (
    'm12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M7.5 4.5l9 5',
    'M5 5h8q3 0 3 3v8q0 3-3 3H5q-3 0-3-3V8q0-3 3-3ZM16 10l6-4v12l-6-4z',
    'M6 3h12q3 0 3 3v12q0 3-3 3H6q-3 0-3-3V6q0-3 3-3ZM7 12l3 3 7-7',
    'M3 3v18h18M8 16v-5m5 5V5m5 11V8',
    'M12 2v10M6 5a9 9 0 1 0 12 0',
    'M5 5l3 3-3 3M8 8a7 7 0 1 1-2 6m5-5 5 3-5 3z',
    'M10 2h4l.5 2.6 1.7.8 2.3-1.4 2.5 2.5-1.4 2.3.8 1.7 2.6.5v3l-2.6.5-.8 1.7 1.4 2.3-2.5 2.5-2.3-1.4-1.7.8L14 23h-4l-.5-2.6-1.7-.8-2.3 1.4L3 18.5l1.4-2.3-.8-1.7L1 14v-3l2.6-.5.8-1.7L3 6.5 5.5 4l2.3 1.4 1.7-.8L10 2zM15.2 12.5a3.2 3.2 0 1 1-6.4 0 3.2 3.2 0 1 1 6.4 0z',
)


def icon(index):
    return line_icon(ICONS[index], '#202124' if index else '#b9185e')


class Window(QMainWindow):
    completed = Signal(object, object, bool)

    def __init__(self, desk, *, preferences=None, render_status=None):
        super().__init__()
        self.desk = desk
        self.preferences = preferences if preferences is not None else WorkbenchPreferences()
        self._backend_status = render_status if render_status is not None else lambda: {}
        desk.live_mode = 'push'
        self.pool = ThreadPoolExecutor(1, thread_name_prefix='desk')
        self.busy = False
        self.completed.connect(self.finish, Qt.ConnectionType.QueuedConnection)
        self.setWindowTitle('SRTP 实验台')
        self.setWindowIcon(icon(0))
        available = self.screen().availableGeometry()
        self.resize(min(1440, available.width()-32), min(900, available.height()-52))
        self.setMinimumSize(820, 630)
        root = QWidget()
        root.setObjectName('shell')
        self.setCentralWidget(root)
        self.shell = QHBoxLayout(root)
        self.shell.setSpacing(0)
        self.rail = QWidget()
        self.shell.addWidget(self.rail)
        self.menu = QVBoxLayout(self.rail)
        self.menu.setSpacing(4)
        title = QHBoxLayout()
        title.setSpacing(10)
        title.setContentsMargins(8, 0, 8, 0)
        logo = QLabel()
        logo.setObjectName('logo')
        logo.setFixedSize(32, 32)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setPixmap(icon(0).pixmap(QSize(21, 21), self.devicePixelRatioF()))
        title.addWidget(logo)
        self.brand = QLabel('SRTP 实验台')
        self.brand.setObjectName('brand')
        self.brand.setAccessibleName('SRTP 实验台')
        title.addWidget(self.brand)
        self.menu.addLayout(title)
        self.menu.addSpacing(22)
        content = QFrame()
        content.setObjectName('content')
        self.shell.addWidget(content, 1)
        self.body = QVBoxLayout(content)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.message.setObjectName('notice')
        self.message.hide()
        self.body.addWidget(self.message)
        self.pages = QStackedWidget()
        self.body.addWidget(self.pages, 1)
        self.capture = CapturePage(desk, self.submit, self.notify)
        self.training = TrainingPage(desk, self.submit)
        self.experiment_context = self.training.context
        self.playback = PlaybackPage(desk, self.submit, self.experiment_context,
                                     library_factory=self.training._record_library)
        self.nav = []
        for i, (label, page, symbol) in enumerate([
                ('采集', self.capture, 1), ('审核与导出', ReviewPage(desk, self.submit), 2),
                ('训练', self.training, 3), ('回看', self.playback, 5)]):
            self.pages.addWidget(page)
            button = Navigation(icon(symbol), '  ' + label)
            button.setObjectName('nav')
            button.setAccessibleName(label)
            button.setIconSize(QSize(21, 21))
            button.setCheckable(True)
            button.setChecked(i == 0)
            button.clicked.connect(lambda checked, index=i: self.select(index))
            self.nav.append(button)
            self.menu.addWidget(button)
        self.menu.addStretch()
        self.connection = QLabel()
        self.connection.setObjectName('connection')
        self.connection.setWordWrap(True)
        self.menu.addWidget(self.connection)
        self.menu.addSpacing(8)
        self.settings_page = SettingsPage(self.preferences, self._render_status, self._settings_busy)
        self.settings_index = self.pages.addWidget(self.settings_page)
        self.settings_button = Navigation(icon(6), '  设置')
        self.settings_button.setObjectName('nav')
        self.settings_button.setAccessibleName('设置')
        self.settings_button.setToolTip('工作台设置')
        self.settings_button.setIconSize(QSize(21, 21))
        self.settings_button.setCheckable(True)
        self.settings_button.clicked.connect(lambda checked: self.select(self.settings_index))
        self.nav.append(self.settings_button)
        self.menu.addWidget(self.settings_button)
        self.exit_button = QPushButton(icon(4), '  退出实验台')
        self.exit_button.setIconSize(QSize(21, 21))
        self.exit_button.setObjectName('exit')
        self.exit_button.clicked.connect(self.close)
        self.menu.addWidget(self.exit_button)
        self.history = [0]
        self.position = 0
        for key, delta in [('Alt+Left', -1), ('Alt+Right', 1)]:
            shortcut = QShortcut(key, self)
            shortcut.activated.connect(lambda step=delta: self.navigate(step))
        self.status_timer = QTimer(self)
        self.status_timer.timeout.connect(self.connection_status)
        self.status_timer.start(1000)
        self.connection_status()
        self.arrange()

    def arrange(self):
        width = self.width()
        narrow = width <= 980
        rail = min(268, max(206, round(width * .18)))
        self.shell.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        self.shell.setContentsMargins(0, 0, 0, 0)
        self.menu.setDirection(QBoxLayout.Direction.LeftToRight if narrow else QBoxLayout.Direction.TopToBottom)
        self.menu.setContentsMargins(12, 12 if narrow else 24, 12, 12 if narrow else 24)
        self.rail.setMinimumWidth(0 if narrow else rail)
        self.rail.setMaximumWidth(16777215 if narrow else rail)
        self.connection.setVisible(not narrow)
        self.brand.setText('SRTP' if narrow else 'SRTP 实验台')
        for button in self.nav:
            button.setFixedHeight(39 if narrow else 45)
        self.settings_button.setText('' if narrow else '  设置')
        if narrow:
            self.settings_button.setFixedWidth(44)
        else:
            self.settings_button.setMinimumWidth(0)
            self.settings_button.setMaximumWidth(16777215)
        side = 24 if narrow else max(round(width*.03), (width-rail-1140)//2)
        self.body.setContentsMargins(side, 24 if narrow else 30, side, 24)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'nav'):
            self.arrange()

    def _settings_busy(self):
        return bool(self.busy or self.desk.active or self.desk.live_capture or self.capture.changing)

    def _render_status(self):
        status = dict(self._backend_status())
        view = self.capture.view
        if (view is not None and view.render_error) or status.get('effective') == 'error':
            status['error'] = True
        return status

    def connection_status(self):
        state = ('正在处理…' if self.busy else '仿真或后台任务运行中'
                 if self.desk.active or self.desk.live else '当前空闲')
        self.connection.setText('本地服务已连接 · ' + state)
        self.exit_button.setEnabled(not (self.busy or self.desk.active or self.desk.live_capture))
        if self.pages.currentWidget() is self.settings_page:
            self.settings_page.refresh()

    def notify(self, message, *, error=False):
        self.message.setObjectName('error' if error else 'notice')
        self.message.style().polish(self.message)
        self.message.setText(message)
        self.message.setVisible(bool(message))

    def navigate(self, step):
        pos = self.position + step
        if 0 <= pos < len(self.history) and self.select(self.history[pos], remember=False):
            self.position = pos

    def show_experiment(self, record_id):
        self.select(2, record_id=record_id)

    def show_saved_record(self, record_id):
        self.select(3, record_id=record_id)

    def show_replay(self, record_id, *, rollout=False):
        self.select(3, record_id=record_id, replay_file="rollout" if rollout else "recorded")

    def select(self, index, *, record_id=None, replay_file=None, remember=True):
        if not 0 <= index < self.pages.count():
            return False
        current = self.pages.currentIndex()
        if (self.busy or (current == 0 and index != 0 and self.desk.live_capture)
                or (index == self.settings_index and self._settings_busy())):
            self.notify('请先结束并保存当前回合。' if self.desk.live_capture else '正在处理，请稍候。')
            for i, button in enumerate(self.nav):
                button.setChecked(i == current)
            return False
        if current == 0 and index != 0 and self.desk.live:
            self.capture.release()
        if remember and index != current:
            self.history[self.position+1:] = [index]
            self.position += 1
        for i, button in enumerate(self.nav):
            button.setChecked(i == index)
        self.notify('')
        self.pages.setCurrentIndex(index)
        page = self.pages.currentWidget()
        if page in (self.training, self.playback):
            if record_id is not None and page is self.playback and replay_file is not None:
                page.request(record_id, rollout=replay_file == "rollout")
            elif record_id is not None:
                self.experiment_context.select_record(record_id)
            self.experiment_context.set_active(True)
        else:
            self.experiment_context.set_active(False)
            page.refresh()
        return True

    def open_record_product(self, record_id, product):
        """Open the explicit existing library detail, through the original artifact validation."""
        record = self.experiment_context.records.get(record_id) or {}
        url = f"/api/artifact/{record_id}/{product}"
        item = next((item for item in record.get("artifacts", []) if item.get("url") == url), None)
        if item is None:
            self.notify("该记录的产物已不可用，请刷新后重试。", error=True)
        elif not self.open_artifact(record_id, item):
            self.notify("正在读取其他资料，请稍后再打开产物。")

    def open_artifact(self, record_id, artifact):
        def load():
            manifest = self.desk.manifest(record_id)
            record = backend.load_json(manifest)
            if artifact not in self.desk.artifacts(record):
                raise ValueError('产物记录已变化，请刷新后重试。')
            key = artifact['url'].rsplit('/', 1)[1] if artifact['url'] else 'dataset_dir'
            root = manifest.parent.resolve(strict=True)
            path = (root / record['files'][key]).resolve(strict=True)
            if not path.is_relative_to(root):
                raise ValueError('产物不在当前记录目录内。')
            if path.is_dir():
                return self.desk.open_folder(record_id)
            if path.suffix.lower() in ('.json', '.log'):
                with path.open('rb') as stream:
                    data = stream.read(2**20 + 1)
                return path, data[:2**20].decode('utf-8', errors='replace') + (
                    '\n…仅预览前 1 MiB，完整文件可另存。' if len(data) > 2**20 else '')
            return path, None

        def display(result):
            if not result:
                return
            path, text = result
            if text is not None:
                dialog = QDialog(self)
                dialog.setWindowTitle(artifact['label'])
                dialog.resize(820, 580)
                layout = QVBoxLayout(dialog)
                editor = QPlainTextEdit()
                editor.setReadOnly(True)
                editor.setPlainText(text)
                layout.addWidget(editor)
                save = QPushButton('另存为')
                save.clicked.connect(dialog.accept)
                layout.addWidget(save)
                if not dialog.exec():
                    return
            destination, _ = QFileDialog.getSaveFileName(self, '另存为', path.name)
            if destination:
                def copy():
                    with path.open('rb') as source, Path(destination).open('xb') as output:
                        copyfileobj(source, output)
                self.submit(copy, lambda _: self.notify('已保存到 ' + destination))
        return self.submit(load, display)

    def submit(self, work, done, quiet=False):
        if self.busy:
            return False
        self.busy = True
        if not quiet:
            self.pages.setEnabled(False)
            self.notify('')
            self.connection_status()
        future = self.pool.submit(work)
        future.add_done_callback(lambda f: self.completed.emit(f, done, quiet))
        return True

    def finish(self, future, done, quiet):
        self.busy = False
        if not quiet:
            self.pages.setEnabled(True)
            self.connection_status()
        try:
            done(future.result())
        except Exception as exc:
            if self.pages.currentIndex() == 0:
                self.capture.release()
                if self.desk.live is None:
                    self.capture.detach()
            self.notify(f'操作失败 · {exc}', error=True)

    def closeEvent(self, event):
        if self.busy or self.desk.active:
            event.ignore()
            self.notify('实验任务正在执行，完成后可退出。')
        elif self.desk.live:
            event.ignore()
            self.capture.release()
            if self.desk.live_capture and not self.desk.live.exited:
                self.notify('尚有未保存的录制，请先点「结束并保存」。')
                return

            def closed(_):
                self.capture.detach()
                self.close()
            self.submit(lambda: self.desk.live_action(dict(action='close')), closed)
        else:
            self.experiment_context.set_active(False)
            self.playback.replay.stop()
            self.playback.replay._dispose_3d()
            self.status_timer.stop()
            self.capture.tick.stop()
            self.capture.commands.shutdown(wait=False, cancel_futures=True)
            self.pool.shutdown(wait=False)
            event.accept()


def configure():
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CompatibilityProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSwapBehavior(QSurfaceFormat.SwapBehavior.DoubleBuffer)
    fmt.setSwapInterval(0)
    QSurfaceFormat.setDefaultFormat(fmt)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--push-tool', choices=tool_names(), default='claw')
    args = parser.parse_args()
    from desktop_render_backend import configure_renderer, renderer_status

    preferences = WorkbenchPreferences()
    configure_renderer(preferences.read().render_mode)
    configure()
    app = QApplication([])
    app.setStyle('Fusion')
    palette = app.palette()
    for role, color in [('Window', '#f7f9fc'), ('Base', '#ffffff'), ('Text', '#202124'),
                        ('WindowText', '#202124'), ('ButtonText', '#202124'),
                        ('Highlight', '#b9185e'), ('HighlightedText', '#ffffff')]:
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
    # Reserve the same exclusive local endpoint without exposing an HTTP service.
    with socket.socket() as guard:
        guard.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            guard.bind((backend.HOST, backend.PORT))
        except OSError:
            QMessageBox.information(None, 'SRTP', '实验台端口已占用。请切回原生窗口，或先在网页版退出实验台。')
            return 1
        try:
            desk = backend.Desk()
            desk.push_tool = resolve_tool(args.push_tool).to_dict()

            def native_worker(*values, **options):
                return NativeWorker(*values, push_tool=desk.push_tool, **options)

            desk.worker_factory = native_worker
            window = Window(desk, preferences=preferences, render_status=renderer_status)
        except Exception as exc:
            QMessageBox.critical(None, '实验台启动失败', str(exc))
            return 1

        def failed(kind, error, trace):
            if sys.stderr:
                sys.__excepthook__(kind, error, trace)
            window.capture.release()
            window.notify(f'已撤控    ·    {error}')
        sys.excepthook = failed
        window.show()
        return app.exec()


if __name__ == '__main__':
    sys.exit(main())
