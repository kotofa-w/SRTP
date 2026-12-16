"""Native read-only catalog. Record identity is independent of a view or status."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import unicodedata

from PySide6.QtCore import QEvent, QRect, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QActionGroup, QColor, QFont, QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QBoxLayout, QButtonGroup, QDialog, QDialogButtonBox, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QMenu, QPushButton, QSizePolicy, QStyledItemDelegate,
    QStyle, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from desktop_navigation import Navigation, line_icon
from desktop_tool_context import tool_labels


NAV_ITEMS = (
    ("recent", "最近使用", "M12 6v6l4 2M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0"),
    ("all", "全部记录", "M5 3h10l4 4v14H5zM14 3v5h5M8 12h8m-8 4h8"),
    ("experiment", "实验与选集", "M4 20h16M6 16v-5m6 5V5m6 11v-8"),
    ("capture", "采集会话", "M4 5h16v14H4zM7 14l3-4 3 4 3-5 2 2"),
    ("dataset", "独立数据集", "M4 6a8 3 0 1 0 16 0 8 3 0 1 0-16 0v12a8 3 0 0 0 16 0V6M4 12a8 3 0 0 0 16 0"),
    ("model", "独立模型", "m12 3 8 4v9l-8 5-8-5V7zm-8 4 8 5 8-5m-8 5v9"),
)
LABELS = {key: label for key, label, _ in NAV_ITEMS}
IMPORT_LABELS = {"record": "外部记录", "trajectory": "轨迹（NPZ）",
                 "dataset": "数据集（LeRobot）", "model": "模型（PT）"}
SOURCES = {"scripted": "脚本", "keyboard": "键盘输入", "browser_keyboard": "网页键盘输入",
           "keyboard_browser": "网页键盘输入", "gamepad": "手柄输入", "keyboard-gamepad": "键盘＋手柄",
           "mixed": "混合来源", "imported": "本地导入", "unspecified": "来源未记录"}
TOOLS = {**tool_labels(), "unknown": "末端未记录"}
ROLE = Qt.ItemDataRole.UserRole
PAGE = 200
RECENT_LIMIT = 8


def _normalize(value):
    return unicodedata.normalize("NFKC", str(value or "")).casefold()


def _stamp(record):
    return (record.get("saved_at") or record.get("created_at") or "").replace("T", " ")[:16]


def has_record_product(record, key):
    if not record.get("files", {}).get(key):
        return False
    if "artifacts" not in record:
        return True
    expected = f"/api/artifact/{record['id']}/{key}"
    return any(artifact.get("url") == expected for artifact in record["artifacts"])


def _source(record):
    value = record.get("source")
    return SOURCES.get(value, value or "来源未记录")


def _tool(record):
    meta = record.get("trajectory_metadata") or {}
    params = meta.get("metadata") or meta.get("parameters") or {}
    dataset = (record.get("results") or {}).get("dataset") or {}
    value = params.get("tool") or record.get("tool") or dataset.get("tool")
    name = value.get("name") if isinstance(value, dict) else value
    if isinstance(name, str) and name in TOOLS:
        return name, TOOLS[name]
    if value is None and record.get("trajectory"):
        return "claw", "夹爪（旧格式）"
    return "unknown", TOOLS["unknown"]


def _place(record):
    imported = record.get("imported") or {}
    kind = imported.get("kind")
    origin = record.get("catalog_origin") or {}
    if record.get("review_export") or kind == "record" and origin.get("kind") == "selection":
        return "experiment", "回合选集", "回合选集"
    if session := record.get("live_session_id"):
        return "capture", f"native:{session}", "单窗采集"
    if kind:
        if kind == "record" and origin.get("kind") == "experiment":
            return "experiment", "实验", "导入实验"
        if kind == "record" and origin.get("kind") == "capture":
            if origin.get("session"):
                return "capture", f"imported:{origin['session']}", "导入采集"
            return "capture", "imported-date:" + str(origin.get("date") or "日期未知"), "导入采集"
        if kind == "trajectory":
            metadata = record.get("trajectory_metadata") or {}
            if isinstance(metadata.get("episodes"), int) and metadata["episodes"] > 1:
                return "dataset", "轨迹数据集（NPZ）", "轨迹数据集"
            return "capture", "imported-date:" + (_stamp(record)[:10] or "日期未知"), "导入轨迹"
        if kind in ("dataset", "model"):
            return kind, IMPORT_LABELS[kind], IMPORT_LABELS[kind]
        if record.get("files", {}).get("model") and not record.get("trajectory"):
            return "model", "外部模型", "外部模型"
        return "experiment", "未关联实验", "外部实验（未关联）"
    if record.get("trajectory") and (record.get("capture_stamp") or record.get("saved_at")):
        return "capture", "date:" + (_stamp(record)[:10] or "日期未知"), "未记录会话"
    return "experiment", "实验", "实验"


@dataclass(frozen=True)
class CatalogEntry:
    record: dict
    group: str
    subgroup: str
    kind: str
    title: str
    stamp: str
    tool: str
    tool_label: str
    status: str
    status_filter: str
    capabilities: frozenset
    search: str

    @property
    def key(self):
        return self.record["id"]


class RecordCatalog:
    """Build an in-memory projection; no scans or writes while filtering."""
    def __init__(self, records, status_text):
        self.entries = []
        for record in records:
            group, subgroup, kind = _place(record)
            title = record.get("label") or record["id"]
            stamp = _stamp(record)
            status = status_text(record)
            tool, tool_label = _tool(record)
            flags = set()
            track = record.get("trajectory")
            model = has_record_product(record, "model")
            rollout_track = has_record_product(record, "rollout_trajectory")
            if (track and ("trajectory" not in record.get("files", {}) or has_record_product(record, "trajectory"))
                    or rollout_track):
                flags.add("replay")
            if rollout_track or has_record_product(record, "rollout"):
                flags.add("trial")
            if model:
                flags.add("model")
                if record.get("scene") != "grasp":
                    flags.add("rollout")
            stop = ((record.get("results") or {}).get("rollout") or {}).get("auto_stop") or {}
            outcome = stop.get("task_passed")
            phase = record.get("status")
            if phase not in ("running", "failed", "interrupted"):
                if outcome is False:
                    status = "闭环未达标"
                elif outcome is True:
                    status = "闭环已通过"
                elif record.get("files", {}).get("model") and not model:
                    status = "模型文件缺失"
            status_filter = ("running" if phase == "running" else "error" if phase in ("failed", "interrupted")
                             else "unmet" if outcome is False else "review" if group == "capture" and
                             record.get("live_session_id") and (record.get("review") or {}).get("state", "pending") == "pending"
                             else "ready")
            source = _source(record)
            imported = record.get("imported") or {}
            scene = {"push": "推物", "grasp": "夹持"}.get(record.get("scene"), "")
            search = _normalize(" ".join(map(str, (title, stamp, record["id"], status, tool_label, scene, kind,
                               LABELS[group], source, imported.get("filename", ""), "导入" if imported else "",
                               "有模型" if model else "", "可试跑 可闭环" if "rollout" in flags else "",
                               "已试跑" if "trial" in flags else ""))))
            self.entries.append(CatalogEntry(record, group, subgroup, kind, title, stamp, tool, tool_label,
                                             status, status_filter, frozenset(flags), search))
        self.entries.sort(key=lambda item: (item.stamp, item.key), reverse=True)
        self.by_id = {entry.key: entry for entry in self.entries}
        self.duplicate_titles = Counter(entry.title for entry in self.entries)
        self.owners = {entry.record["trajectory"]: entry.key for entry in self.entries
                       if entry.group == "capture" and entry.record.get("trajectory")}

    def matches(self, text="", *, group="all", tool="all", status="all", capability="all",
                current=None, recent=(), session=None):
        words = _normalize(text).split()
        if group == "recent" and not words:
            keys = [key for key in dict.fromkeys([current, *recent]) if key in self.by_id]
            ids = [key for key in keys if key != current][:RECENT_LIMIT]
            if current in self.by_id:
                ids.insert(0, current)
            pool = [self.by_id[key] for key in ids]
        else:
            pool = self.entries
        return [entry for entry in pool if (group in ("all", "recent") or entry.group == group)
                and (session is None or entry.subgroup == session)
                and (tool == "all" or entry.tool == tool)
                and (status == "all" or entry.status_filter == status)
                and (capability == "all" or capability in entry.capabilities)
                and all(word in entry.search for word in words)]

    def sessions(self, entries):
        """Group by proven session identities, or visibly by a legacy date."""
        groups = defaultdict(list)
        for entry in entries:
            groups[entry.subgroup].append(entry)
        return tuple(groups.items())

    def related(self, entry):
        """Return only named artifacts and explicit, known record relationships."""
        record = entry.record
        items = []
        if entry.group != "capture" and record.get("trajectory"):
            target = self.owners.get(record["trajectory"])
            if target and target != entry.key:
                items.append(("来源回合 · " + self.by_id[target].title, target, None))
            items.append(("轨迹", entry.key, "trajectory"))
        for field, title in (("model", "BC 模型"), ("evaluation", "评价报告"), ("training", "训练报告"),
                             ("rollout", "闭环报告"), ("rollout_trajectory", "闭环轨迹"),
                             ("import_report", "导入来源")):
            if has_record_product(record, field):
                items.append((title, entry.key, field))
        export = record.get("review_export") or record.get("catalog_origin") or {}
        for source in export.get("records", ()):
            target = source.get("id")
            name = source.get("label") or target or "未命名回合"
            if target in self.by_id and target != entry.key:
                items.append(("来源回合 · " + name, target, None))
            else:
                items.append(("来源回合 · " + name + "（原记录未入库）", None, None))
        return list(dict.fromkeys(items))




SESSION_ROLE, META_ROLE, END_ROLE, STATUS_ROLE = (int(ROLE) + n for n in range(1, 5))
FILTERS = (
    ("tool", "末端", (("all", "全部末端"), *TOOLS.items())),
    ("status", "状态", (("all", "全部状态"), ("running", "进行中"), ("review", "待复核"),
        ("ready", "已保存或完成"), ("unmet", "闭环未达标"), ("error", "失败或中断"))),
    ("capability", "可用产物", (("all", "全部用途"), ("replay", "可回看"),
        ("model", "有模型"), ("rollout", "可试跑"), ("trial", "已试跑"))),
)
FILTER_LABELS = {key: dict(choices) for key, _, choices in FILTERS}

CATALOG_STYLE = """
QFrame#recordRail { background:#edf3f9; border-right:1px solid #dfe2e6; }
QPushButton#nav { border-radius:6px; }
QLabel#libraryEyebrow { color:#5f646c; font-size:12px; font-weight:600; }
QLabel#libraryHeading { font-size:23px; font-weight:700; }
QLabel#librarySummary { color:#5f646c; font-size:13px; }
QLabel#libraryDetailName, QLabel#libraryEmptyTitle { color:#202124; font-weight:600; }
QTreeWidget#libraryRows, QFrame#libraryEmpty { background:#fff; border:1px solid #dfe2e6; border-radius:10px;
  padding:3px 0; outline:0; }
QTreeWidget#libraryLinks { background:transparent; border:none; outline:0; }
QFrame#libraryDetails { background:white; border:1px solid #dfe2e6; border-radius:10px; }
QLabel#recordImportNotice { color:#183c57; background:#e6f2fc; border:1px solid #b9daf7;
  border-radius:6px; padding:7px 10px; font-size:13px; }
QLabel#recordImportError { color:#a82d29; background:#fff1ef; border:1px solid #e2aea8;
  border-radius:6px; padding:7px 10px; font-size:13px; }
"""


def _font(base, pixels, *, bold=False):
    font = QFont(base)
    font.setPixelSize(pixels)
    font.setBold(bold)
    return font


class _RecordRow(QStyledItemDelegate):
    """Two semantic lines, custom painted so a long CJK name cannot widen the dialog."""
    def sizeHint(self, option, index):
        return QSize(0, 55)

    @staticmethod
    def _text(painter, rect, label, font, color, align=Qt.AlignmentFlag.AlignLeft):
        if not label or rect.width() < 14:
            return
        painter.setFont(font)
        painter.setPen(QColor(color))
        label = QFontMetrics(font).elidedText(label, Qt.TextElideMode.ElideRight, rect.width())
        painter.drawText(rect, align | Qt.AlignmentFlag.AlignVCenter, label)

    def paint(self, painter, option, index):
        painter.save()
        rect = option.rect.adjusted(5, 1, -5, -1)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected or option.state & QStyle.StateFlag.State_MouseOver:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#fde7f1" if selected else "#f0f4f8"))
            painter.drawRoundedRect(rect, 7, 7)
            if selected:
                painter.setBrush(QColor("#df357e"))
                painter.drawRoundedRect(rect.x() + 2, rect.y() + 10, 2, rect.height() - 20, 1, 1)
        else:
            painter.setPen(QColor("#eef1f5"))
            painter.drawLine(rect.x() + 11, rect.bottom(), rect.right() - 10, rect.bottom())
        x, y, w = rect.x() + 13, rect.y() + 5, rect.width() - 25
        title, meta = index.data() or "", index.data(META_ROLE) or ""
        tool, status = index.data(END_ROLE) or "", index.data(STATUS_ROLE) or ""
        title_font, small = _font(option.font, 15, bold=selected), _font(option.font, 12)
        right = Qt.AlignmentFlag.AlignRight
        if index.data(SESSION_ROLE):
            w -= 22
            self._text(painter, QRect(x + w + 2, y, 19, 43), "›",
                       _font(option.font, 23), "#5f646c", right)
        if w >= 530:
            tool_w = 103 if tool else 0
            status_w = 118 if status else 0
            prefix = w - tool_w - status_w
            self._text(painter, QRect(x, y, prefix - 7, 22), title, title_font, "#202124")
            self._text(painter, QRect(x, y + 23, prefix - 7, 17), meta, small, "#5f646c")
            self._text(painter, QRect(x + prefix, y, tool_w - 9, 43), tool, small, "#5f646c", right)
            self._text(painter, QRect(x + prefix + tool_w, y, status_w, 43), status,
                       small, "#923154" if selected else "#3c4651", right)
        else:
            extra = min(116, w // 3) if tool or status else 0
            self._text(painter, QRect(x, y, w - extra - 6, 22), title, title_font, "#202124")
            self._text(painter, QRect(x, y + 23, w - extra - 6, 17), meta, small, "#5f646c")
            self._text(painter, QRect(x + w - extra, y, extra, 22), status,
                       small, "#923154" if selected else "#3c4651", right)
            self._text(painter, QRect(x + w - extra, y + 23, extra, 17), tool, small, "#5f646c", right)
        painter.restore()


def _plain_label(text="", name="librarySummary"):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName(name)
    return label


def _quiet_button(text):
    button = QPushButton(text)
    button.setObjectName("compact")
    button.setAutoDefault(False)
    return button


def _flat_list(name):
    tree = QTreeWidget()
    tree.setObjectName(name)
    tree.setColumnCount(1)
    tree.setHeaderHidden(True)
    tree.setRootIsDecorated(False)
    tree.setItemsExpandable(False)
    tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tree.setUniformRowHeights(True)
    tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    tree.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
    tree.setTextElideMode(Qt.TextElideMode.ElideRight)
    tree.setMouseTracking(True)
    tree.setMinimumWidth(0)
    return tree


class RecordLibrary(QDialog):
    """Choose an existing record explicitly; browsing never changes jobs or files."""
    def __init__(self, parent, records, *, current=None, recent=(), status_text,
                 importer=None, import_options=()):
        super().__init__(parent)
        self.setObjectName("recordLibrary")
        self.setWindowTitle("实验记录库")
        self.setStyleSheet(CATALOG_STYLE)
        space = self.screen().availableGeometry()
        self.setMinimumSize(630, 460)
        self.resize(min(1130, max(630, space.width() - 40)), min(735, max(460, space.height() - 52)))
        self.catalog = RecordCatalog(records, status_text)
        self.status_text = status_text
        self.import_running = False
        self.current = current if current in self.catalog.by_id else None
        self.recent = tuple(dict.fromkeys(key for key in recent if key in self.catalog.by_id))
        self.current_group = ("recent" if self.current or self.recent else "experiment"
                              if self.catalog.matches(group="experiment") else "all")
        self.selection = None
        self.preview_key = self.current
        self.session = None
        self.limit = PAGE
        self.rows = []
        self.narrow_details_open = False
        self.long_enter_guard = QTimer(self, singleShot=True)
        self.filters = {key: "all" for key, _, _ in FILTERS}

        shell = QHBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("recordRail")
        rail.setFixedWidth(195)
        shell.addWidget(rail)
        nav_layout = QVBoxLayout(rail)
        nav_layout.setContentsMargins(14, 20, 14, 16)
        nav_layout.setSpacing(4)
        nav_layout.addWidget(_plain_label("浏览记录", "libraryEyebrow"))
        self.nav_buttons = {}
        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        for key, label, path in NAV_ITEMS:
            if key == "experiment":
                nav_layout.addSpacing(14)
                nav_layout.addWidget(_plain_label("分类", "libraryEyebrow"))
            button = Navigation(line_icon(path), "  " + label)
            button.setObjectName("nav")
            button.setAccessibleName(label)
            button.setAutoDefault(False)
            button.setCheckable(True)
            button.setChecked(key == self.current_group)
            button.setIconSize(QSize(19, 19))
            button.setFixedHeight(42)
            button.clicked.connect(lambda checked, scope=key: self._go(scope) if checked else None)
            self.nav_group.addButton(button)
            self.nav_buttons[key] = button
            nav_layout.addWidget(button)
        nav_layout.addStretch()

        pane = QWidget()
        shell.addWidget(pane, 1)
        content = QVBoxLayout(pane)
        content.setContentsMargins(23, 17, 22, 16)
        content.setSpacing(10)
        self.title = _plain_label(name="libraryHeading")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        content.addWidget(self.title)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        content.addLayout(toolbar)
        self.search = QLineEdit()
        self.search.setObjectName("recordSearch")
        self.search.setAccessibleName("搜索记录")
        self.search.setPlaceholderText("搜索名称、日期、来源或编号")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(0)
        toolbar.addWidget(self.search, 1)
        self.filter_button = _quiet_button("筛选")
        self.filter_button.setObjectName("recordFilters")
        self.filter_button.setAccessibleName("筛选")
        self.filter_menu = QMenu(self.filter_button)
        self.filter_menu.setObjectName("recordFilterMenu")
        self.filter_actions = {}
        for key, label, choices in FILTERS:
            submenu = self.filter_menu.addMenu(label)
            group = QActionGroup(submenu)
            group.setExclusive(True)
            actions = {}
            for value, text in choices:
                action = submenu.addAction(text)
                action.setData(value)
                action.setCheckable(True)
                action.setChecked(value == "all")
                group.addAction(action)
                actions[value] = action
            group.triggered.connect(lambda action, field=key: self._set_filter(field, action.data()))
            self.filter_actions[key] = actions
        self.filter_button.setMenu(self.filter_menu)
        toolbar.addWidget(self.filter_button)
        self.import_button = _quiet_button("导入…")
        self.import_button.setObjectName("recordLibraryImport")
        self.import_button.setAccessibleName("导入实验记录、数据集或模型")
        self.import_button.setToolTip("从本机导入已有资料；不会覆盖原文件或自动运行实验。")
        self.import_menu = QMenu(self.import_button)
        self.import_menu.setObjectName("recordLibraryImportMenu")
        if importer:
            for kind, label in import_options:
                action = self.import_menu.addAction(label)
                action.setData(kind)
                action.triggered.connect(lambda checked=False, selected=kind: (
                    importer(self, selected) if not self.import_running else None))
        self.import_button.setMenu(self.import_menu)
        toolbar.addWidget(self.import_button)
        self.import_button.setVisible(bool(importer and import_options))
        self.import_note = _plain_label(name="recordImportNotice")
        self.import_note.setWordWrap(True)
        self.import_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.import_note.hide()
        content.addWidget(self.import_note)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        content.addLayout(bar)
        self.back = _quiet_button("‹ 返回会话")
        self.back.setObjectName("recordSessionBack")
        self.back.setAccessibleName("返回采集会话列表")
        self.back.clicked.connect(lambda: self._go("capture"))
        bar.addWidget(self.back)
        self.note = _plain_label()
        self.note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar.addWidget(self.note, 1)
        self.clear_filters = _quiet_button("清除筛选")
        self.clear_filters.setObjectName("recordFiltersClear")
        self.clear_filters.clicked.connect(self._clear_filters)
        bar.addWidget(self.clear_filters)

        self.body = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.body.setSpacing(12)
        content.addLayout(self.body, 1)
        list_panel = QWidget()
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(5)
        self.tree = _flat_list("libraryRows")
        self.tree.setAccessibleName("实验记录或采集会话")
        self.tree.setItemDelegate(_RecordRow(self.tree))
        self.tree.itemClicked.connect(self._click_row)
        self.tree.itemDoubleClicked.connect(self._double_open)
        self.tree.currentItemChanged.connect(self._preview)
        self.tree.installEventFilter(self)
        list_layout.addWidget(self.tree, 1)
        self.empty_panel = QFrame()
        self.empty_panel.setObjectName("libraryEmpty")
        empty_layout = QVBoxLayout(self.empty_panel)
        empty_layout.setContentsMargins(18, 15, 18, 15)
        empty_layout.setSpacing(8)
        empty_layout.addStretch()
        self.empty_title = _plain_label(name="libraryEmptyTitle")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        self.empty_hint = _plain_label()
        self.empty_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_hint.setWordWrap(True)
        empty_layout.addWidget(self.empty_hint)
        self.clear_search_and_filters = _quiet_button("清除搜索和筛选")
        self.clear_search_and_filters.setObjectName("recordEmptyReset")
        self.clear_search_and_filters.clicked.connect(self._clear_constraints)
        empty_layout.addWidget(self.clear_search_and_filters, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch()
        list_layout.addWidget(self.empty_panel, 1)
        self.details_toggle = _quiet_button("查看关联详情")
        self.details_toggle.setObjectName("recordDetailsToggle")
        self.details_toggle.clicked.connect(self._toggle_details)
        list_layout.addWidget(self.details_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(list_panel, 1)

        self.detail_frame = QFrame()
        self.detail_frame.setObjectName("libraryDetails")
        detail = QVBoxLayout(self.detail_frame)
        detail.setContentsMargins(13, 11, 13, 9)
        detail.setSpacing(5)
        detail.addWidget(_plain_label("记录详情", "libraryEyebrow"))
        self.detail_name = _plain_label(name="libraryDetailName")
        self.detail_name.setWordWrap(True)
        self.detail_name.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        detail.addWidget(self.detail_name)
        self.detail_note = _plain_label()
        self.detail_note.setWordWrap(True)
        self.detail_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        detail.addWidget(self.detail_note)
        self.details = _flat_list("libraryLinks")
        self.details.setAccessibleName("关联资料和来源回合；双击或按回车打开")
        self.details.installEventFilter(self)
        self.details.itemDoubleClicked.connect(lambda node, _: self._accept_target(node))
        detail.addWidget(self.details, 1)
        self.detail_spacer = QWidget()
        detail.addWidget(self.detail_spacer, 1)
        self.body.addWidget(self.detail_frame)

        footer = QHBoxLayout()
        content.addLayout(footer)
        self.more = _quiet_button("显示更多")
        self.more.clicked.connect(self._more)
        footer.addWidget(self.more)
        footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        self.choose_button = buttons.button(QDialogButtonBox.StandardButton.Open)
        self.choose_button.setObjectName("primary")
        self.cancel_button = buttons.button(QDialogButtonBox.StandardButton.Cancel)
        self.cancel_button.setText("取消")
        for button in buttons.buttons():
            button.setDefault(False)
            button.setAutoDefault(False)
        buttons.accepted.connect(self._choose)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        self.timer = QTimer(self, singleShot=True, interval=110)
        self.timer.timeout.connect(self.render)
        self.search.textChanged.connect(self._search_changed)
        self.search.installEventFilter(self)
        self.render()
        self.search.setFocus()

    def import_message(self, message, *, error=False):
        self.import_note.setObjectName("recordImportError" if error else "recordImportNotice")
        self.import_note.style().unpolish(self.import_note)
        self.import_note.style().polish(self.import_note)
        self.import_note.setToolTip(message)
        self.import_note.setText(message if len(message) <= 240 else message[:237] + "…")
        self.import_note.setVisible(bool(message))

    def set_import_running(self, running):
        self.import_running = running
        self.import_button.setEnabled(not running)
        self.cancel_button.setEnabled(not running)
        self._preview(self.tree.currentItem())

    def reject(self):
        # Import has committed user-picked input to an ongoing worker; don't destroy its callback target.
        if not self.import_running:
            super().reject()

    def reveal_import(self, records, key):
        self.catalog = RecordCatalog(records, self.status_text)
        entry = self.catalog.by_id.get(key)
        if entry is None:
            self.render()
            return False
        self.search.clear()
        self.current_group = entry.group
        self.session = entry.subgroup if entry.group == "capture" else None
        self.nav_buttons[self.current_group].setChecked(True)
        self.preview_key = key
        self._clear_filters()
        if not self.tree.currentItem():
            # Imported manifests can be old or mixed with a long session. The new row must remain visible.
            relevant = self.catalog.matches(group=self.current_group, session=self.session)
            self.preview_key = key
            self.limit = max(PAGE, next(i for i, item in enumerate(relevant, 1) if item.key == key))
            self.render()
        selected = self.tree.currentItem()
        if selected:
            self.tree.scrollToItem(selected)
        return bool(selected and self.preview_key == key)

    def _set_filter(self, field, value):
        self.filters[field] = value
        self.limit = PAGE
        self.timer.stop()
        self.render()

    def _clear_filters(self):
        for key in self.filters:
            self.filters[key] = "all"
            self.filter_actions[key]["all"].setChecked(True)
        self.limit = PAGE
        self.timer.stop()
        self.render()

    def _clear_constraints(self):
        self.search.clear()
        self._clear_filters()
        self.search.setFocus()

    def _row(self, title, meta="", tool="", status="", *, target=None, session=None, tip=""):
        item = QTreeWidgetItem([title])
        if target:
            item.setData(0, ROLE, target)
        if session:
            item.setData(0, SESSION_ROLE, session)
        for role, value in ((META_ROLE, meta), (END_ROLE, tool), (STATUS_ROLE, status)):
            item.setData(0, role, value)
        item.setData(0, Qt.ItemDataRole.AccessibleDescriptionRole,
                     "；".join(filter(None, (meta, tool, status, "查看回合" if session else ""))))
        item.setToolTip(0, tip or " · ".join(filter(None, (title, meta, tool, status))))
        self.tree.addTopLevelItem(item)
        return item

    def _record_row(self, entry):
        title = entry.title
        short_id = "编号 " + entry.key[-8:] if self.catalog.duplicate_titles[title] > 1 else ""
        if self.current_group == "recent" and entry.key == self.current and not self.search.text().strip():
            title = "当前 · " + title
        source = _source(entry.record)
        if entry.kind == "外部实验（未关联）":
            source += " · 未关联"
        elif entry.record.get("imported") and source != "本地导入":
            source += " · 导入"
        stamp = entry.stamp or "日期未知"
        meta = " · ".join(filter(None, (short_id, stamp, source)))
        return self._row(title, meta, entry.tool_label, entry.status,
                         target=(entry.key, None),
                         tip=f"{title}\n{stamp} · {source} · {entry.tool_label} · {entry.status}\n编号：{entry.key}")

    @staticmethod
    def _session_text(key, entries):
        prefix, _, value = key.partition(":")
        source = sorted({_source(entry.record) for entry in entries})
        source = source[0] if len(source) == 1 else "混合来源"
        if prefix in ("native", "imported"):
            if prefix == "imported":
                dates = ((entry.record.get("catalog_origin") or {}).get("date") for entry in entries)
            else:
                dates = (str(entry.record.get("created_at") or entry.stamp).replace("T", " ")[:16]
                         for entry in entries)
            started = min(filter(None, dates), default="日期未知")
            kind = "导入采集会话" if prefix == "imported" else "采集会话"
            return f"{kind} · {started}", f"{source} · 编号 {value[-8:]}"
        hint = "按导入日期" if prefix == "imported-date" else "按保存日期"
        return f"未记录会话 · {value}", f"{source} · {hint}"

    def _go(self, scope, session=None):
        self.timer.stop()
        self.current_group, self.session = scope, session
        self.nav_buttons[scope].setChecked(True)
        self.preview_key = None
        self.limit = PAGE
        self.render()

    def _search_changed(self):
        self.limit = PAGE
        self.timer.start()

    def _more(self):
        self.limit += PAGE
        self.render()

    def render(self):
        text = self.search.text().strip()
        sessions = self.current_group == "capture" and self.session is None and not text
        matches = self.catalog.matches(text, group=self.current_group, session=self.session,
                                       current=self.current, recent=self.recent, **self.filters)
        sessions_by_key = (dict(self.catalog.sessions(self.catalog.matches(group="capture")))
                           if sessions or self.session else {})
        with QSignalBlocker(self.tree):
            self.tree.clear()
            self.rows = []
            previous = None
            if sessions:
                groups = self.catalog.sessions(matches)
                for key, entries in groups[:self.limit]:
                    all_entries = sessions_by_key[key]
                    title, meta = self._session_text(key, all_entries)
                    total, count = len(all_entries), len(entries)
                    suffix = f"{total} 回合" if total == count else f"{count}/{total} 回合"
                    self.rows.append(self._row(title, meta, status=suffix, session=key,
                                               tip=f"{title}\n{meta} · {suffix}"))
                count = len(groups)
                note = f"{count} 组 · {len(matches)} 个回合" if any(
                    key.startswith(("date:", "imported-date:")) for key, _ in groups
                ) else f"{count} 个会话 · {len(matches)} 个回合"
            else:
                for entry in matches[:self.limit]:
                    item = self._record_row(entry)
                    self.rows.append(item)
                    if entry.key == self.preview_key:
                        previous = item
                if previous:
                    self.tree.setCurrentItem(previous)
                count = len(matches)
                note = f"{count} 条记录"
        self._preview(self.tree.currentItem())
        self.title.setText(self._session_text(self.session, sessions_by_key[self.session])[0] if self.session
                           else "搜索全部记录" if text and self.current_group == "recent"
                           else LABELS[self.current_group])
        self.title.setToolTip(self.title.text())
        self.back.setVisible(bool(self.session))
        if count > self.limit:
            note += f" · 已显示前 {self.limit} 项"
        labels = [FILTER_LABELS[key][value] for key, value in self.filters.items() if value != "all"]
        if labels:
            note += " · " + " / ".join(labels)
        self.note.setText(note)
        self.note.setToolTip(note)
        self.filter_button.setText(f"筛选 · {len(labels)}" if labels else "筛选")
        self.clear_filters.setVisible(bool(labels) and bool(count))
        self.more.setVisible(count > self.limit)
        self.tree.setVisible(bool(count))
        self.empty_panel.setVisible(not count)
        if not count:
            no_independent_assets = self.current_group in ("model", "dataset") and not self.catalog.matches(
                group=self.current_group)
            if no_independent_assets:
                kind = "模型" if self.current_group == "model" else "数据集"
                heading = "暂无独立" + kind
                hint = "随实验保存的" + kind + "仍在「实验与选集」的关联详情里。"
            elif text or labels:
                heading, hint = "没有匹配的记录", "这个视图仍应用搜索或筛选条件。"
            elif self.current_group == "recent":
                heading, hint = "尚无打开历史", "从左侧选择一个类别查看记录。"
            else:
                heading, hint = "这里还没有记录", "可以从左侧切换类别查找。"
            self.empty_title.setText(heading)
            self.empty_hint.setText(hint)
            self.clear_search_and_filters.setText(
                "清除搜索和筛选" if text and labels else "清除搜索" if text else "清除筛选")
            self.clear_search_and_filters.setVisible(bool(text or labels))

    def _preview(self, node, _previous=None):
        target = node.data(0, ROLE) if node else None
        has_session = bool(node and node.data(0, SESSION_ROLE))
        self.choose_button.setText("查看回合" if has_session else "打开记录")
        self.choose_button.setEnabled(not self.import_running and bool(target or has_session))
        self.preview_key = target[0] if target else None
        self.details.clear()
        entry = self.catalog.by_id.get(self.preview_key)
        if not entry:
            self.detail_name.clear()
            self.detail_note.setText("选择一条记录，查看来源与产物。")
        else:
            related = self.catalog.related(entry)
            self.detail_name.setText(QFontMetrics(self.detail_name.font()).elidedText(
                entry.title, Qt.TextElideMode.ElideRight, 236))
            self.detail_name.setToolTip(entry.title)
            summary = f"{entry.kind} · {_source(entry.record)}\n{entry.stamp or '日期未知'} · {entry.tool_label}"
            self.detail_note.setText(summary + ("\n暂无关联资料。" if not related else ""))
            self.detail_note.setToolTip(f"{summary}\n编号：{entry.key}")
            for label, key, detail in related:
                missing = "（原记录未入库）"
                text = "原记录未入库 · " + label.removesuffix(missing) if not key else label
                item = QTreeWidgetItem([text])
                item.setToolTip(0, label)
                if key:
                    item.setData(0, ROLE, (key, detail))
                else:
                    item.setForeground(0, QColor("#5f646c"))
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                self.details.addTopLevelItem(item)
        has_links = bool(self.details.topLevelItemCount())
        self.details.setVisible(has_links)
        self.detail_spacer.setVisible(not has_links)
        self._arrange()

    def _arrange(self):
        wide = self.width() >= 1050
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        if self.body.direction() != direction:
            self.body.setDirection(direction)
        self.detail_frame.setMinimumWidth(245 if wide else 0)
        self.detail_frame.setMaximumWidth(245 if wide else 16777215)
        self.detail_frame.setMaximumHeight(16777215 if wide else 156)
        self.detail_frame.setVisible(wide or (bool(self.preview_key) and self.narrow_details_open))
        self.details_toggle.setVisible(not wide and bool(self.preview_key))
        self.details_toggle.setText("收起关联详情" if self.narrow_details_open else "查看关联详情")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "details_toggle"):
            self._arrange()

    def _toggle_details(self):
        self.narrow_details_open = not self.narrow_details_open
        self._arrange()

    def _enter_session(self, node):
        if key := node.data(0, SESSION_ROLE):
            self.long_enter_guard.start(QApplication.doubleClickInterval())
            self._go("capture", key)
            self.tree.setFocus()
            return True
        return False

    def _click_row(self, node, _column):
        self._enter_session(node)

    def _double_open(self, node, _column):
        if not self.long_enter_guard.isActive():
            self._enter_session(node) or self._accept_target(node)

    def _choose(self):
        node = self.tree.currentItem()
        if node:
            self._enter_session(node) or self._accept_target(node)

    def _accept_target(self, node):
        if not self.import_running and node and (target := node.data(0, ROLE)):
            self.selection = tuple(target)
            self.accept()
            return True
        return False

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if watched is self.search and key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.timer.isActive():
                    self.timer.stop()
                    self.render()
                if self.rows:
                    if not self.tree.currentItem():
                        self.tree.setCurrentItem(self.rows[0 if key != Qt.Key.Key_Up else -1])
                    self.tree.setFocus()
                elif self.clear_search_and_filters.isVisible():
                    self.clear_search_and_filters.setFocus()
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if watched is self.tree:
                    self._choose()
                    return True
                if watched is self.details:
                    self._accept_target(self.details.currentItem())
                    return True
        return super().eventFilter(watched, event)
