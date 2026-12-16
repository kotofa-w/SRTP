"""Native read-only catalog. Record identity is independent of a view or status."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import unicodedata

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)


GROUPS = {"experiment": "实验与选集", "capture": "采集回合", "asset": "独立数据集／模型"}
IMPORT_LABELS = {"record": "外部记录", "trajectory": "轨迹（NPZ）",
                 "dataset": "数据集（LeRobot）", "model": "模型（PT）"}
SOURCES = {"scripted": "脚本", "keyboard": "键盘输入", "browser_keyboard": "网页键盘输入",
           "keyboard_browser": "网页键盘输入", "gamepad": "手柄输入", "keyboard-gamepad": "键盘＋手柄",
           "mixed": "混合来源", "imported": "本地导入", "unspecified": "来源未记录"}
TOOLS = {"claw": "夹爪", "plate": "推板", "unknown": "末端未记录"}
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


def _tool(record):
    meta = record.get("trajectory_metadata") or {}
    params = meta.get("metadata") or meta.get("parameters") or {}
    dataset = (record.get("results") or {}).get("dataset") or {}
    value = params.get("tool") or record.get("tool") or dataset.get("tool")
    name = value.get("name") if isinstance(value, dict) else value
    if name in ("claw", "plate"):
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
                return "asset", "轨迹数据集（NPZ）", "轨迹数据集"
            return "capture", "imported-date:" + (_stamp(record)[:10] or "日期未知"), "导入轨迹"
        if kind in ("dataset", "model"):
            return "asset", IMPORT_LABELS[kind], IMPORT_LABELS[kind]
        if record.get("files", {}).get("model") and not record.get("trajectory"):
            return "asset", "外部模型", "外部模型"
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
            source = SOURCES.get(record.get("source"), record.get("source") or "")
            imported = record.get("imported") or {}
            scene = {"push": "推物", "grasp": "夹持"}.get(record.get("scene"), "")
            search = _normalize(" ".join(map(str, (title, stamp, record["id"], status, tool_label, scene, kind,
                               GROUPS[group], source, imported.get("filename", ""), "导入" if imported else "",
                               "有模型" if model else "", "可试跑 可闭环" if "rollout" in flags else "",
                               "已试跑" if "trial" in flags else ""))))
            self.entries.append(CatalogEntry(record, group, subgroup, kind, title, stamp, tool, tool_label,
                                             status, status_filter, frozenset(flags), search))
        self.entries.sort(key=lambda item: (item.stamp, item.key), reverse=True)
        self.by_id = {entry.key: entry for entry in self.entries}
        self.duplicate_titles = Counter((entry.title, entry.stamp) for entry in self.entries)
        self.owners = {entry.record["trajectory"]: entry.key for entry in self.entries
                       if entry.group == "capture" and entry.record.get("trajectory")}

    def matches(self, text="", *, group="all", tool="all", status="all", capability="all",
                current=None, recent=()):
        words = _normalize(text).split()
        if group == "recent" and not words:
            keys = [key for key in dict.fromkeys([current, *recent]) if key in self.by_id]
            pool = [self.by_id[key] for key in keys[:RECENT_LIMIT + 1]] if keys else self.entries[:RECENT_LIMIT]
        else:
            pool = self.entries
        return [entry for entry in pool if (group in ("all", "recent") or entry.group == group)
                and (tool == "all" or entry.tool == tool)
                and (status == "all" or entry.status_filter == status)
                and (capability == "all" or capability in entry.capabilities)
                and all(word in entry.search for word in words)]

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
        return items


def _combo(parent, label, options):
    box = QComboBox(parent)
    box.setAccessibleName(label)
    for key, name in options:
        box.addItem(name, key)
    return box


class RecordLibrary(QDialog):
    """Searchable record dialog; opening, filtering and cancelling never select a record."""
    def __init__(self, parent, records, *, current=None, recent=(), status_text):
        super().__init__(parent)
        self.setWindowTitle("实验记录库")
        self.setMinimumSize(550, 420)
        self.resize(840, 620)
        self.catalog = RecordCatalog(records, status_text)
        self.current, self.recent, self.selection = current, tuple(recent), None
        self.limit = PAGE
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setAccessibleName("查找实验记录")
        self.search.setPlaceholderText("搜索名称、日期、记录编号、来源或末端")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.group = _combo(self, "记录类别", (("recent", "当前与最近"), ("all", "全部类别"), *GROUPS.items()))
        self.tool = _combo(self, "末端", (("all", "全部末端"), *TOOLS.items()))
        self.status = _combo(self, "运行状态", (("all", "全部状态"), ("running", "进行中"), ("review", "待复核"),
              ("ready", "已保存或完成"), ("unmet", "闭环未达标"), ("error", "失败或中断")))
        self.capability = _combo(self, "可用产物", (("all", "全部用途"), ("replay", "可回看"),
                                                  ("model", "有模型"), ("rollout", "可试跑"), ("trial", "已试跑")))
        for box in (self.group, self.tool, self.status, self.capability):
            filters.addWidget(box)
            box.currentIndexChanged.connect(self._filters_changed)
        self.note = QLabel()
        self.note.setObjectName("muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("记录和关联产物")
        self.tree.setHeaderLabels(["记录", "日期", "末端", "状态 / 来源"])
        self.tree.setUniformRowHeights(True)
        header = self.tree.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        self.tree.setColumnWidth(3, 190)
        layout.addWidget(self.tree, 1)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.more = QPushButton("显示更多")
        self.more.clicked.connect(self._more)
        footer.addWidget(self.more)
        footer.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Open | QDialogButtonBox.StandardButton.Cancel)
        self.choose_button = buttons.button(QDialogButtonBox.StandardButton.Open)
        self.choose_button.setText("打开记录")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.choose_button.setAutoDefault(False)
        self.choose_button.setDefault(False)
        buttons.accepted.connect(self._choose)
        buttons.rejected.connect(self.reject)
        footer.addWidget(buttons)
        self.tree.currentItemChanged.connect(self._selection_changed)
        self.tree.itemActivated.connect(self._activated)
        self.tree.itemExpanded.connect(self._expand)
        self.timer = QTimer(self, singleShot=True, interval=110)
        self.timer.timeout.connect(self.render)
        self.search.textChanged.connect(self._search_changed)
        self.search.installEventFilter(self)
        self.render()
        self.search.setFocus()

    def _filters_changed(self):
        self.timer.stop()
        self.limit = PAGE
        self.render()

    def _search_changed(self):
        self.limit = PAGE
        self.timer.start()

    def _more(self):
        self.limit += PAGE
        self.render()

    def _heading(self, container, text):
        node = QTreeWidgetItem(container, [text])
        node.setFlags(node.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        font = node.font(0)
        font.setBold(True)
        node.setFont(0, font)
        return node

    def _row(self, container, entry):
        record = entry.record
        source = SOURCES.get(record.get("source"), record.get("source") or "")
        label = entry.title
        if self.catalog.duplicate_titles[(entry.title, entry.stamp)] > 1:
            label = f"{label} · {entry.key[-8:]}"
        origin = "导入" if record.get("imported") and "导入" not in entry.status else ""
        remark = " · ".join(dict.fromkeys(filter(None, (entry.status, origin,
                                                     source if source != "本地导入" else ""))))
        node = QTreeWidgetItem(container, [label, entry.stamp, entry.tool_label, remark])
        node.setData(0, ROLE, (entry.key, None))
        node.setToolTip(0, " · ".join(filter(None, (label, entry.kind, source, entry.key))))
        node.setToolTip(3, remark if source else remark + " · 来源未记录")
        if entry.group != "capture":
            details = self.catalog.related(entry)
            if details:
                node.setData(0, ROLE + 1, details)
                node.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
        return node

    def _expand(self, node):
        children = node.data(0, ROLE + 1)
        if not children or node.childCount():
            return
        for label, key, detail in children:
            missing = "（原记录未入库）"
            child = QTreeWidgetItem(node, [label.removesuffix(missing), "", "",
                                           "原记录未入库" if label.endswith(missing) else ""])
            child.setToolTip(0, label)
            if key:
                child.setData(0, ROLE, (key, detail))
            else:
                child.setFlags(child.flags() & ~Qt.ItemFlag.ItemIsSelectable)
        node.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.DontShowIndicatorWhenChildless)

    def render(self):
        text = self.search.text()
        group = self.group.currentData()
        matches = self.catalog.matches(text, group=group, tool=self.tool.currentData(),
              status=self.status.currentData(), capability=self.capability.currentData(),
              current=self.current, recent=self.recent)
        tab = self.tree.currentItem()
        previous = tab.data(0, ROLE) if tab else (self.current, None) if self.current else None
        self.tree.clear()
        selected = None
        present = matches[:self.limit]
        recent = group == "recent" and not text.strip()
        if recent:
            for entry in present:
                node = self._row(self.tree, entry)
                if entry.key == self.current:
                    node.setText(0, "当前 · " + node.text(0))
                if tuple(previous or ()) == (entry.key, None):
                    selected = node
        else:
            buckets = defaultdict(lambda: defaultdict(list))
            totals = defaultdict(int)
            for entry in matches:
                totals[entry.group, entry.subgroup] += 1
            for entry in present:
                buckets[entry.group][entry.subgroup].append(entry)
            for key in GROUPS:
                if key not in buckets:
                    continue
                sections = buckets[key]
                category = self._heading(self.tree, GROUPS[key])
                category.setExpanded(True)
                for subgroup, entries in sections.items():
                    total = totals[key, subgroup]
                    count = f"{len(entries)} 条" if total == len(entries) else f"显示 {len(entries)}/{total} 条"
                    stamp = entries[0].stamp or "日期未知"
                    if key == "capture":
                        prefix, _, value = subgroup.partition(":")
                        if prefix in ("native", "imported"):
                            kind = "导入采集会话" if prefix == "imported" else "采集会话"
                            caption = f"{kind} · {stamp} · {value[-6:]}"
                        else:
                            qualifier = "按导入日期" if prefix == "imported-date" else "按保存日期"
                            caption = f"{value} · 未记录会话（{qualifier}）"
                        parent = self._heading(category, f"{caption}（{count}）")
                        parent.setExpanded(bool(text.strip()))
                    elif key == "asset":
                        parent = self._heading(category, f"{subgroup}（{count}）")
                        parent.setExpanded(True)
                    else:
                        parent = category
                    for entry in entries:
                        node = self._row(parent, entry)
                        if tuple(previous or ()) == (entry.key, None):
                            selected = node
        if selected is not None:
            ancestor = selected.parent()
            while ancestor is not None:
                ancestor.setExpanded(True)
                ancestor = ancestor.parent()
            self.tree.setCurrentItem(selected)
        self._selection_changed(self.tree.currentItem())
        message = f"{len(matches)} 条记录"
        if text.strip() and group == "recent":
            message = "正在搜索全部记录 · " + message
        elif recent and not (self.current or self.recent):
            message = "尚无打开历史 · 显示最近保存的记录"
        if not matches:
            message = "无匹配记录。请清除搜索或筛选条件。"
        if len(matches) > self.limit:
            message += f" · 显示前 {self.limit} 条，可继续展开或搜索。"
        self.note.setText(message)
        self.more.setVisible(len(matches) > self.limit)

    def _selection_changed(self, node, _previous=None):
        self.choose_button.setEnabled(bool(node and node.data(0, ROLE)))

    def _choose(self):
        node = self.tree.currentItem()
        if node and node.data(0, ROLE):
            self.selection = tuple(node.data(0, ROLE))
            self.accept()
        elif node:
            node.setExpanded(not node.isExpanded())

    def _activated(self, node, _column):
        if node.data(0, ROLE):
            self._choose()

    def eventFilter(self, watched, event):
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                if self.timer.isActive():
                    self.timer.stop()
                    self.render()
                if not self.tree.currentItem():
                    first = self.tree.topLevelItem(0)
                    if first:
                        self.tree.setCurrentItem(first)
                self.tree.setFocus()
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                if self.timer.isActive():
                    self.timer.stop()
                    self.render()
                if len(self.catalog.matches(self.search.text(), group=self.group.currentData(),
                        tool=self.tool.currentData(), status=self.status.currentData(),
                        capability=self.capability.currentData(), current=self.current, recent=self.recent)) == 1:
                    if not self.tree.currentItem():
                        last = self.tree.topLevelItem(0)
                        while last and last.childCount() == 1 and not last.data(0, ROLE):
                            last = last.child(0)
                        if last:
                            self.tree.setCurrentItem(last)
                    self._choose()
                else:
                    self.tree.setFocus()
                return True
        return super().eventFilter(watched, event)
