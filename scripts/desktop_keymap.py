"""Native key map using the existing V28 keyboard and controller artwork."""
from pathlib import Path
import xml.etree.ElementTree as ET

from PySide6.QtCore import Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QStackedWidget, QVBoxLayout, QWidget)


CAPS = {
    'key-idle': ('#98aeb9', '#253441', '#40596a'),
    'key-base': ('#132e2a', '#a5e2d3', '#75b5a6'),
    'key-arm': ('#192e4a', '#bfdbf1', '#86abc9'),
    'key-stop': ('#4e2021', '#ffc0b6', '#cf8d85'),
}


def keyboard(content):
    # The keyboard portion of the local document is also valid XML.
    fragment = content.split('<div id="keymap-keyboard">', 1)[1].split('<div id="keymap-xbox"', 1)[0]
    keys = ET.fromstring('<div>' + fragment)
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    diagram = QFrame()
    diagram.setObjectName('diagram')
    layout.addWidget(diagram)
    rows = QHBoxLayout(diagram)
    for index, group in enumerate(keys[0]):
        column = QVBoxLayout()
        column.setSpacing(4)
        rows.addLayout(column, 0 if index else 1)
        column.addStretch()
        for row in group:
            line = QHBoxLayout()
            column.addLayout(line)
            line.setSpacing(4)
            kind = row.get('class').split()[-1]
            if kind in ('home', 'bottom'):
                line.setContentsMargins(24 if kind == 'home' else 54, 0, 0 if kind == 'home' else 40, 0)
            for key in row:
                cap = QLabel(key.text)
                cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
                ink, paper, edge = CAPS[key.get('class').split()[0]]
                cap.setStyleSheet(f'color:{ink}; background:{paper}; border:1px solid {edge};'
                                  'border-bottom-width:3px; border-radius:5px; font-weight:600')
                cap.setFixedHeight(30)
                if index or kind == 'edge':
                    cap.setFixedWidth(30 if index else 230)
                line.addWidget(cap, 1)
    cards = QHBoxLayout()
    layout.addLayout(cards)
    for section in keys[1]:
        box = QFrame()
        box.setObjectName('panel')
        cards.addWidget(box, 4 if not cards.count() else 5)
        lines = QVBoxLayout(box)
        title = QLabel(section[0].text)
        title.setObjectName('heading')
        lines.addWidget(title)
        for entry in section[1]:
            line = QHBoxLayout()
            binding = QLabel(''.join(entry[0].itertext()))
            binding.setFixedWidth(94)
            binding.setStyleSheet('font-weight:600')
            line.addWidget(binding)
            line.addWidget(QLabel(entry[1].text), 1)
            lines.addLayout(line)
        lines.addStretch()
    note = QLabel('中键拖动环绕底盘圆盘，滚轮缩放，Home 复位视角。按住 Shift 微调。空格或 Esc 停轮并释放控制。')
    note.setWordWrap(True)
    note.setObjectName('muted')
    layout.addWidget(note)
    return page


def controller(content):
    fragment = content.split('<svg id="keymap-controller-diagram"', 1)[1]
    svg = ('<svg xmlns:xlink="http://www.w3.org/1999/xlink"' +
           fragment.split('<g class="controller-compact-labels"', 1)[0] + '</svg>')
    # Qt SVG uses xlink and presentation attributes instead of the page CSS.
    svg = svg.replace(' href=', ' xlink:href=').replace('<text ', '<text font-family="Microsoft YaHei UI" dy="6" ')
    for name, style in [('controller-label', 'fill="#f6e8cf" font-size="17" font-weight="600"'),
                        ('controller-detail', 'fill="#cedde4" font-size="15"'),
                        ('controller-label controller-stop', 'fill="#ffa99c" font-size="17"')]:
        svg = svg.replace(f'class="{name}"', style)
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(0, 0, 0, 0)
    panel = QFrame()
    panel.setObjectName('diagram')
    body = QVBoxLayout(panel)
    figure = QSvgWidget()
    figure.load(svg.encode())
    figure.setMinimumHeight(280)
    figure.renderer().setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
    body.addWidget(figure)
    legend = QLabel('LB  底盘      LB + RB  机械臂      Y / A  肘部升降      B  停轮并释放控制')
    legend.setAlignment(Qt.AlignmentFlag.AlignCenter)
    legend.setStyleSheet('color:#d3dfe4')
    body.addWidget(legend)
    layout.addWidget(panel, 1)
    note = QLabel('取得控制后可用右杆环绕视角。按住 X 微调。启用运动前松开 LB 并让运动键回中，切换模式时也要回中。')
    note.setObjectName('muted')
    note.setWordWrap(True)
    layout.addWidget(note)
    return page


class Keymap(QDialog):
    def __init__(self, parent, *, plate=False):
        super().__init__(parent)
        self.setWindowTitle('键位图')
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("""
            QFrame#diagram { background:#111d26; border:1px solid #344d5c; border-radius:10px }
            QPushButton:checked { background:#fde7f1; color:#b9185e; border-color:#ebafcb; font-weight:700 }
        """)
        self.resize(min(1020, parent.window().width()-28), min(720, parent.window().height()-28))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)
        top = QHBoxLayout()
        title = QLabel('键位图')
        title.setObjectName('heading')
        top.addWidget(title)
        top.addStretch()
        close = QPushButton('关闭')
        close.clicked.connect(self.accept)
        top.addWidget(close)
        outer.addLayout(top)
        tabs = QHBoxLayout()
        outer.addLayout(tabs)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)
        stack = QStackedWidget()
        scroll.setWidget(stack)
        content = Path(__file__).with_name('experiment-desk.html').read_text(encoding='utf8')
        if plate:
            content = content.replace('夹爪', '推板无开合')
        for index, (name, build) in enumerate([('键盘', keyboard), ('Xbox One', controller)]):
            stack.addWidget(build(content))
            button = QPushButton(name)
            button.setAutoDefault(False)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setChecked(index == 0)
            button.clicked.connect(lambda checked, i=index: stack.setCurrentIndex(i))
            tabs.addWidget(button)
        tabs.addStretch()


def show_keymap(parent, *, plate=False):
    dialog = Keymap(parent, plate=plate)
    dialog.exec()
    dialog.deleteLater()
