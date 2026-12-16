"""Native experiment controls and results for the shared V28 Desk."""

from functools import partial
from importlib import import_module
from pathlib import Path

from PySide6.QtCore import Qt, QSettings, QSignalBlocker
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QScrollArea, QSizePolicy,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from desktop_tool_context import tool_label as registered_tool_label
from desktop_records import RecordLibrary, has_record_product
from desktop_experiment_state import RecordContext, replay_products, training_actions
from experiment_desk_review import tool_label

backend = import_module("experiment-desk")
STAGES = {"trial": "键盘试采", "evaluate": "离线评价", "export": "导出数据集",
          "train": "GPU 训练", "rollout": "闭环仿真"}
SOURCES = {"scripted": "脚本轨迹", "keyboard": "键盘采集（待人工复核）",
           "gamepad": "手柄采集（待人工复核）", "keyboard-gamepad": "键盘＋手柄采集（待人工复核）",
           "imported": "本地导入", "mixed": "混合来源", "unspecified": "未记录来源"}
SCENES = {"push": "推物", "grasp": "夹持"}
FIELDS = {"target_distance": "目标距离（米）", "lateral_tolerance": "横向容差（米）",
          "seed": "随机种子", "trial_seconds": "试采时长（秒）"}
IMPORTS = {
    "record": ("已有实验记录或选集（JSON）", "实验记录与选集 (record.json batch.json)"),
    "trajectory": ("轨迹与元数据（NPZ）", "轨迹 (*.npz)"),
    "dataset": ("LeRobot 数据集文件夹", ""),
    "model": ("BC 模型（PT）", "BC 检查点 (*.pt)"),
}


def _model(record):
    return bool(record and record.get("files", {}).get("model"))


def _imported(record):
    return (record or {}).get("imported") or {}


def _status(record):
    stage = STAGES.get(record.get("stage"))
    status = record["status"]
    if status == "running":
        return f"正在{stage}" if stage else "运行中"
    if status == "failed":
        return f"{stage}失败" if stage else "运行失败"
    if status == "interrupted":
        return "已中断"
    results = record.get("results", {})
    if "rollout" in results:
        return "试跑已完成"
    if _model(record) and not has_record_product(record, "model"):
        return "模型文件缺失"
    if "training" in results:
        return "模型可下载"
    if _model(record):
        return "模型已就绪"
    if "evaluation" in results:
        return "评价已完成"
    if "dataset" in results:
        return "数据集已导出"
    if _imported(record).get("kind") == "dataset":
        return "数据集已导入"
    if _imported(record):
        return "已导入"
    return "轨迹已保存" if record.get("trajectory") else "已完成"


def _next(record):
    if not record or record["status"] == "running":
        return "pipeline", ""
    if _model(record) and not has_record_product(record, "model"):
        return None, "记录中的模型文件已不可用。"
    if has_record_product(record, "model") and record.get("scene") != "grasp":
        return "rollout", "模型试跑使用固定初态，不代表其他初态或实体效果。"
    if not record.get("trajectory"):
        return None, "此记录没有可评价或训练的轨迹。"
    if record["status"] in ("failed", "interrupted"):
        if record.get("stage") == "evaluate":
            return "evaluate", "可重试评价，已保存的产物会保留。"
        if record.get("stage") in ("export", "train"):
            return "train", "可重试导出或训练，已完成的步骤会复用。"
    results = record.get("results", {})
    if (record.get("review_export") and "dataset" in results
            and "evaluation" not in results and "training" not in results):
        return "pipeline", "可先评价再训练；已导出的选集会复用。"
    if "evaluation" not in results:
        return "evaluate", "下一步可评价这条轨迹。"
    if "training" not in results:
        return "train", "下一步可继续 GPU 训练。" if "dataset" in results else "下一步可导出数据集并训练。"
    return None, "可在「回看」查看已保存的轨迹、报告与模型。"


def _time(value):
    return value[:16].replace("T", " ") if value else "—"


def _source(item):
    return SOURCES.get(item.get("source"), item.get("source") or "未记录来源")


def _label(text, name="", wrap=False):
    label = QLabel(str(text if text is not None else "—"))
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setObjectName(name)
    if wrap:
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _stack(widget):
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    return layout


def _panel(row, weight):
    card = QFrame()
    card.setObjectName("panel")
    row.addWidget(card, weight, Qt.AlignmentFlag.AlignTop)
    layout = _stack(card)
    layout.setContentsMargins(18, 18, 18, 18)
    return layout


def _disclosure(layout, title):
    toggle = QPushButton("＋  " + title)
    toggle.setCheckable(True)
    toggle.setStyleSheet("QPushButton {text-align:left; padding:4px 0; border:0; color:#b9185e; "
                        "background:transparent; font-weight:600;} QPushButton:hover {color:#861040;}")
    layout.addWidget(toggle)
    body = QWidget()
    body.hide()
    layout.addWidget(body)
    toggle.toggled.connect(body.setVisible)
    toggle.toggled.connect(lambda opened: toggle.setText(("－  " if opened else "＋  ") + title))
    return toggle, _stack(body)


def _combo(layout, title):
    label = _label(title)
    label.setStyleSheet("font-weight:600")
    layout.addWidget(label)
    combo = QComboBox()
    combo.setAccessibleName(title)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    layout.addWidget(combo)
    return combo


def _options(combo, entries, selected):
    with QSignalBlocker(combo):
        combo.clear()
        for key, text in entries:
            combo.addItem(text, key)
            combo.setItemData(combo.count() - 1, text, Qt.ItemDataRole.ToolTipRole)
        combo.setCurrentIndex(max(0, combo.findData(selected)))


def _summary(record):
    yield "实验", record.get("label") or record["id"]
    yield "记录编号", record["id"]
    yield "创建时间", _time(record.get("created_at"))
    if record.get("saved_at"):
        yield "采集保存时间", _time(record["saved_at"])
    yield "来源", _source(record)
    yield "场景", SCENES.get(record.get("scene"), record.get("scene"))
    if record.get("trajectory") or _model(record):
        yield "末端", tool_label(record)
    if _imported(record):
        kind = _imported(record).get("kind")
        imported = {"record": "已有实验记录", "trajectory": "轨迹文件", "dataset": "LeRobot 数据集", "model": "BC 模型"}
        yield "导入类型", imported.get(kind, "本地文件")
    trajectory_info = record.get("trajectory_metadata") or {}
    if _imported(record) and trajectory_info:
        yield "回合数 / 帧数", f"{trajectory_info.get('episodes', 1)} / {trajectory_info.get('frames', '—')}"
    meta = trajectory_info.get("metadata") or {}
    if meta.get("key_event_count") == 0 and not meta.get("gamepad_event_count"):
        yield "试采复核", "未记录到操作输入"
    if params := record.get("params"):
        criteria = f"目标 {params['target_distance']} m / 横向容差 {params['lateral_tolerance']} m"
        if _imported(record):
            yield "评价参数", criteria
        else:
            yield "参数", f"{criteria} / 种子 {params['seed']} / 试采 {params['trial_seconds']} s"


def _metrics(results):
    def check(value):
        return "已通过" if value is True else "未通过" if value is False else "未记录"

    if evaluation := results.get("evaluation"):
        yield "达到暂定平面条件 / 总段数", f"{evaluation.get('planar_target_count', '—')} / {evaluation.get('episode_count', '—')}"
        yield "评价帧数", evaluation.get("frames")
    if dataset := results.get("dataset"):
        yield "数据集段数 / 帧数", f"{dataset.get('episodes', '—')} / {dataset.get('frames', '—')}"
        yield "数据回读一致性", check(dataset.get("readback_matches"))
    if training := results.get("training"):
        yield "训练设备", training.get("gpu") or training.get("device")
        yield "GPU 实测", check(training.get("gpu_verified"))
        yield "训练步数", training.get("steps")
        yield "训练 / 验证帧数", f"{training.get('train_frames', '—')} / {training.get('validation_frames', '—')}"
        mse = training.get("validation_normalized_mse")
        yield "验证集归一化均方误差", f"{mse:.6g}" if mse is not None else "无验证集"
        yield "模型重新载入", check(training.get("reload_verified"))
    if rollout := results.get("rollout"):
        yield "固定起点试跑是否达标", check((rollout.get("auto_stop") or {}).get("task_passed"))
        forward = (rollout.get("planar") or {}).get("forward_progress_m")
        if isinstance(forward, (int, float)):
            yield "闭环采样前移", f"{forward*1000:.2f} mm"
        physics = rollout.get("physics") or {}
        yield "末端 / 非末端接触步数", f"{physics.get('hand_contact_steps', '—')} / {physics.get('nonhand_robot_contact_steps', '—')}"


def _episodes(layout, record):
    sources = record.get("review_export", {}).get("records", [])
    results = record.get("results", {})
    episodes = {e["episode_index"]: e for e in results.get("evaluation", {}).get("episodes", [])}
    training = results.get("training", {})
    train = set(training.get("train_episodes", []))
    validation = set(training.get("validation_episodes", []))
    indexes = set(range(len(sources))) | episodes.keys() | train | validation
    if not indexes:
        return
    table = QTreeWidget()
    table.setAccessibleName("逐回合结果")
    table.setRootIsDecorated(False)
    table.setHeaderLabels(["回合", "前进距离（cm）", "最大横向偏差（mm）", "平面条件", "训练归属"])
    for i in sorted(indexes):
        source = sources[i] if i < len(sources) else {}
        name = source.get("label") or source.get("id")
        episode = episodes.get(i, {})
        forward = episode.get("forward_progress_m")
        lateral = episode.get("max_abs_lateral_offset_m")
        met = episode.get("planar_target_met")
        row = QTreeWidgetItem([
            f"{i+1} · {name}" if name else str(i+1),
            f"{forward*100:.2f}" if forward is not None else "—",
            f"{lateral*1000:.2f}" if lateral is not None else "—",
            "达到" if met is True else "未达到" if met is False else "—",
            "训练集" if i in train else "验证集" if i in validation else "未记录" if training else "—",
        ])
        row.setToolTip(0, source.get("id", ""))
        table.addTopLevelItem(row)
    for column in range(table.columnCount()):
        table.resizeColumnToContents(column)
    table.setFixedHeight(min(280, 68 + len(indexes) * table.sizeHintForRow(0)))
    layout.addWidget(table)


class TrainingPage(QWidget):
    def __init__(self, desk, submit):
        super().__init__()
        self.desk, self.submit = desk, submit
        self.settings = QSettings("SRTP", "ExperimentDesk")
        self.context = RecordContext(desk, submit, settings=self.settings, parent=self)
        self.previous_record = None
        self.started = None
        self.draft = None
        layout = _stack(self)
        layout.addWidget(_label("训练", "pageTitle"))
        layout.addWidget(_label("选择轨迹评价与训练，或用已有模型试跑。点击明确的运行按钮才会启动作业。", "muted", True))
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        layout.addWidget(self.scroll)
        content = QWidget()
        self.scroll.setWidget(content)
        self.row = QVBoxLayout(content)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(14)
        left = _panel(self.row, 1)
        self.controls_card = left.parentWidget()
        self.controls_card.setMaximumWidth(910)
        self._controls(left)
        self.results_card = QWidget()
        left.addWidget(self.results_card)
        self.right = _stack(self.results_card)
        heading = QHBoxLayout()
        self.right.addLayout(heading)
        heading.addWidget(_label("当前状态", "muted"))
        self.status = _label("尚未选择", "status")
        heading.addWidget(self.status)
        heading.addStretch()
        self.model_tools = QWidget()
        model = _stack(self.model_tools)
        model.addWidget(self.model_replay)
        self.model_note = _label("", "muted", True)
        model.addWidget(self.model_note)
        self.right.addWidget(self.model_tools)
        self.model_tools.hide()
        self.detail = QWidget()
        self.right.addWidget(self.detail)
        self.row.addStretch()
        self.context.changed.connect(self._context_changed)
        self._context_changed()

    @property
    def records(self):
        return self.context.records

    @property
    def trajectories(self):
        return self.context.trajectories

    @property
    def state(self):
        return self.context.state

    @property
    def selected(self):
        return self.context.selected

    @property
    def recent(self):
        return list(self.context.recent)

    def _controls(self, left):
        heading = QHBoxLayout()
        heading.addWidget(_label("准备训练或试跑", "heading"), 1)
        self.new_button = QPushButton("新建实验")
        self.new_button.setObjectName("compact")
        self.new_button.setAccessibleName("新建实验")
        self.new_button.clicked.connect(self._new)
        heading.addWidget(self.new_button)
        left.addLayout(heading)
        left.addWidget(_label("实验记录"))
        self.record_current = _label("", "muted", True)
        self.record_current.hide()
        left.addWidget(self.record_current)
        self.record = QPushButton("打开记录库…")
        self.record.setAccessibleName("打开实验记录库")
        self.record.setStyleSheet("QPushButton {text-align:left;}")
        self.record.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.record.clicked.connect(self._choose_record)
        left.addWidget(self.record)
        self.record_note = _label("", "muted", True)
        left.addWidget(self.record_note)
        self.trajectory_input = QWidget()
        left.addWidget(self.trajectory_input)
        self.trajectory = _combo(_stack(self.trajectory_input), "选择训练轨迹")
        self.trajectory_info = _label("", "muted", True)
        left.addWidget(self.trajectory_info)
        self.advanced, body = _disclosure(left, "高级操作")
        self.copy = QPushButton("沿用参数新建")
        self.copy.clicked.connect(self._copy)
        body.addWidget(self.copy)
        body.addWidget(_label("新实验参数", "muted"))
        grid = QGridLayout()
        body.addLayout(grid)
        self.fields = {}
        for i, (key, title) in enumerate(FIELDS.items()):
            field = self.fields[key] = QLineEdit()
            field.setAccessibleName(title)
            grid.addWidget(_label(title), i // 2 * 2, i % 2)
            grid.addWidget(field, i // 2 * 2 + 1, i % 2)
        self.next_step = _label("", "muted", True)
        left.insertWidget(left.indexOf(self.advanced), self.next_step)
        self.primary_actions = QVBoxLayout()
        left.insertLayout(left.indexOf(self.advanced), self.primary_actions)
        self.secondary_actions = QVBoxLayout()
        body.addLayout(self.secondary_actions)
        self.actions = {}
        for action, title in [
            ("trial", "在独立窗口试录"), ("pipeline", "评价 → 导出 → GPU 训练"),
            ("evaluate", "只评价"), ("train", "导出并 GPU 训练"), ("rollout", "用此模型试跑"),
        ]:
            button = self.actions[action] = QPushButton(title)
            button.clicked.connect(partial(self._run, action))
            self.secondary_actions.addWidget(button)
        self.actions['trial'].setToolTip('启动独立的键盘试采仿真；不是查看已有记录。')
        self.actions['evaluate'].setToolTip('启动对已选轨迹的离线评价，不训练模型。')
        self.actions['train'].setToolTip('启动 GPU 训练；如需要，先导出数据集。')
        self.actions['pipeline'].setToolTip('启动评价、数据集导出和 GPU 训练作业。')
        self.actions['rollout'].setToolTip('使用已有模型启动一次固定起点仿真，不重新训练。')
        self.model_replay = QPushButton("去回看结果", self)
        self.model_replay.setObjectName("compact")
        self.model_replay.setToolTip("在回看页打开已保存的轨迹，不启动作业。")
        self.model_replay.setObjectName("record_product_rollout_trajectory")
        self.model_replay.clicked.connect(self._replay_model)
        self.model_replay.hide()
        tool = registered_tool_label(getattr(self.desk, "push_tool", "claw"))
        self.trial_note = _label(f"{tool}推物试采会打开终端和 WSLg 窗口。在终端操作，按 Q 保存。采集结果需人工复核。",
                                 "muted", True)
        body.addWidget(self.trial_note)
        self.message = _label("", "notice", True)
        self.message.hide()
        left.addWidget(self.message)
        self.trajectory.currentIndexChanged.connect(self._sync)
        self._sync()

    def _choose_import(self, library, kind):
        if not self.state or self.state["busy"]:
            library.import_message("实验台正忙，请结束当前操作后再导入。", error=True)
            return
        title, file_filter = IMPORTS[kind]
        if kind == "dataset":
            path = QFileDialog.getExistingDirectory(
                library, "选择包含 meta/info.json 和 meta/srtp_tool.json 的 LeRobot 数据集目录")
        else:
            prompt = {
                "record": "选择已有实验的 record.json 或选集 batch.json（请保留相邻产物）",
                "trajectory": "选择轨迹 NPZ（同名 JSON 放在旁边）",
                "model": "选择本项目兼容的 BC 模型",
            }[kind]
            path, _ = QFileDialog.getOpenFileName(library, prompt, "", file_filter)
        if not path:
            return

        def load():
            try:
                key = self.desk.import_artifact(Path(path), kind)
            except Exception as exc:
                # Report worker failures inside the modal, not behind it.
                return None, None, str(exc) or type(exc).__name__
            try:
                return key, self.desk.state(), None
            except Exception:
                # The file was already accepted; do not tell the user to import it twice.
                return key, None, None

        def finished(outcome):
            key, state, problem = outcome
            library.set_import_running(False)
            if problem is not None:
                library.import_message("导入失败 · " + problem, error=True)
                return
            if state is not None:
                self.render(state)  # Retain the active experiment, its recents and new-experiment input.
                if library.reveal_import(state["records"], key):
                    library.import_message("已导入并定位 · " + title + "。尚未切换当前记录。")
                    return
            library.import_message("已导入，但暂未刷新到列表。请重新打开记录库查找，不必重复导入。")

        library.set_import_running(True)
        library.import_message("正在校验并导入资料，请稍候。")
        if not self.submit(load, finished, quiet=True):
            library.set_import_running(False)
            library.import_message("正在处理其他操作，请稍后重试。", error=True)

    def refresh(self):
        return self.context.refresh()

    def select_record(self, record_id):
        self.context.select_record(record_id)

    def _record_library(self, parent=None):
        return RecordLibrary(self if parent is None else parent, list(self.records.values()),
                             current=self.selected, recent=self.recent, status_text=_status,
                             importer=self._choose_import,
                             import_options=tuple((kind, title) for kind, (title, _) in IMPORTS.items()))

    def _choose_record(self):
        dialog = self._record_library()
        if dialog.exec() and dialog.selection:
            key, detail = dialog.selection
            if key in self.records:
                self.context.select_record(key)
                if detail in ("trajectory", "rollout_trajectory"):
                    self._replay(self.records[key], detail == "rollout_trajectory")
                elif detail:
                    self.window().open_record_product(key, detail)
            else:
                self.message.setText("记录已不可用，请打开记录库重新选择。")
                self.message.show()
        dialog.deleteLater()

    def _new(self):
        self.context.clear()
        self.trajectory.setCurrentIndex(0)
        self.trajectory.setFocus(Qt.FocusReason.OtherFocusReason)

    def _replay_model(self):
        if record := self.context.current:
            original, trial = replay_products(record)
            if original or trial:
                self._replay(record, trial)

    def render(self, state):
        self.context.apply_snapshot(state)

    def _select(self, key, *, remember=False):
        self.context.select_record(key, remember=remember)

    def _context_changed(self):
        entries = [("", "选择轨迹" if self.trajectories else "暂无轨迹")]
        for key, trajectory in self.trajectories.items():
            name = trajectory.get("label") or key
            if not name.startswith("键盘采集 "):
                name = f"{name} · {_source(trajectory)}"
            entries.append((key, f"{tool_label(trajectory)} · {name}"))
        _options(self.trajectory, entries, self.trajectory.currentData())
        record = self.context.current
        key = self.selected
        if key != self.previous_record:
            if self.previous_record == "" and key:
                self.draft = {name:field.text() for name,field in self.fields.items()}
            self.previous_record = key
            self.message.hide()
            self.scroll.verticalScrollBar().setValue(0)
            params = ((record or {}).get("params") or {}) if key else (self.draft or {})
            for name, field in self.fields.items():
                field.setText(str(params.get(name, backend.DEFAULTS[name])))
        title = (record.get("label") or key) if record else ""
        self.record_current.setText(f"当前：{title}" if record else "")
        self.record_current.setToolTip(title)
        self.record_current.setVisible(bool(record))
        action = "切换记录…" if record else "打开记录库…"
        self.record.setText(action)
        self.record.setAccessibleName(action)
        self.record.setToolTip("查找并打开既有实验及其结果；外部资料也从记录库导入。")
        if self.started and self.started[0] == key and record and record["status"] == "running":
            self.message.setText("试采已启动，请在打开的终端中操作。" if self.started[1] == "trial" else "任务已启动，结果将自动更新。")
            self.message.show()
        elif self.started:
            self.started = None
            self.message.hide()
        self._sync()
        self._show_record(record)
        self.results_card.setVisible(bool(record))

    def _sync(self):
        record = self.records.get(self.selected)
        trajectory = self.trajectories.get(self.trajectory.currentData())
        self.trajectory.setToolTip(
            f"{self.trajectory.currentText()}\n为新实验选择评价或训练数据，不打开旧实验。")
        if _imported(record):
            note = "已从本机导入。保留原始类型和末端，不等于已完成新的实验。"
        elif not record:
            note = ""
        else:
            note = "当前记录已关联轨迹与参数。" if record.get("trajectory") else "当前记录没有关联轨迹。"
        self.record_note.setText(note)
        self.record_note.setVisible(bool(note))
        self.trajectory_input.setVisible(not record)
        self.copy.setVisible(bool(record and record.get("params") and record.get("trajectory")))
        self.trial_note.setVisible(not record)
        for field in self.fields.values():
            field.setEnabled(not record)
        if record:
            info = ("关联轨迹 · " + _source(record) if record.get("trajectory")
                    else "此模型没有关联轨迹。" if _model(record) else "尚未保存轨迹")
        elif trajectory:
            scene = trajectory.get("scene")
            info = " / ".join(filter(None, [_source(trajectory), tool_label(trajectory), SCENES.get(scene, scene),
                                            f"{trajectory.get('episodes', '—')} 段 · {trajectory.get('frames', '—')} 帧"]))
        else:
            info = ""
        self.trajectory_info.setText(info)
        self.trajectory_info.setVisible(bool(info))
        allowed = training_actions(None if self.context.selection_pending or self.context.unavailable_record else self.state,
                                   record, trajectory)
        primary, note = _next(record)
        if self.context.selection_pending:
            note = "正在读取所选记录…"
        elif self.context.unavailable_record:
            note = "记录不可用，请从记录库重新选择。"
        elif not (record or trajectory):
            note = "从记录库继续已有实验或导入资料；新建时从轨迹下拉框选择输入。"
        elif record and record.get("status") == "running":
            note = "当前作业正在运行，不会自动开始下一步。"
        self.next_step.setText(note)
        self.next_step.setVisible(bool(note))
        results = (record or {}).get("results", {})
        ready = bool(record.get("trajectory") if record else trajectory)
        evaluate = not record or (ready and "evaluation" not in results)
        train = not record or (ready and "training" not in results)
        rollout = bool(record and has_record_product(record, "model") and record.get("scene") != "grasp")
        replay = any(replay_products(record))
        self.actions["train"].setText("GPU 训练" if "dataset" in results else "导出并 GPU 训练")
        self.actions["pipeline"].setText("评价 → GPU 训练" if "dataset" in results else "评价 → 导出 → GPU 训练")
        busy = bool(self.state and self.state.get("busy"))
        if hasattr(self, "model_tools"):
            self.model_tools.setVisible(replay)
            self.model_replay.setVisible(replay)
            self.model_replay.setEnabled(replay)
            self.model_note.setText("只读取已保存的轨迹，不启动仿真。")
        visible = dict(trial=not record, pipeline=evaluate and train, evaluate=evaluate, train=train, rollout=rollout)
        primary = primary if primary is not None and allowed[primary] and visible[primary] else None
        self.record.setObjectName("primary" if not busy and primary is None and not record else "")
        self.record.style().unpolish(self.record)
        self.record.style().polish(self.record)
        for action, button in self.actions.items():
            target = self.primary_actions if action == primary else self.secondary_actions
            if target.indexOf(button) == -1:
                target.addWidget(button)
            button.setVisible(visible[action])
            button.setEnabled(allowed[action] and visible[action])
            button.setObjectName("primary" if action == primary else "")
            button.style().unpolish(button)
            button.style().polish(button)

    def _copy(self):
        record = self.records[self.selected]
        self._new()
        for key, value in record["params"].items():
            if key in self.fields:
                self.fields[key].setText(str(value))
        index = self.trajectory.findData(record.get("trajectory"))
        self.trajectory.setCurrentIndex(max(0, index))
        self.message.setText("已带入原记录参数，修改后可新建实验。" if index > 0 else
                             "已带入原参数；原轨迹不在新建列表，请重新选择。")
        self.message.show()

    def _run(self, action):
        if self.context.selection_pending or self.context.unavailable_record:
            return
        if not training_actions(self.state, self.context.current,
                                self.trajectories.get(self.trajectory.currentData())).get(action):
            return
        request = dict(action=action)
        if self.selected:
            request["record_id"] = self.selected
        else:
            try:
                for key, field in self.fields.items():
                    cast = type(backend.DEFAULTS[key])
                    try:
                        request[key] = cast(field.text())
                    except ValueError:
                        raise ValueError(f"请检查{FIELDS[key]}的数值。") from None
                backend.parameters(request)
                if request["target_distance"] < .001:
                    raise ValueError("目标距离不得小于 0.001 米。")
            except ValueError as error:
                self.advanced.setChecked(True)
                self.message.setText(str(error))
                self.message.show()
                return
            if action != "trial":
                request["trajectory_id"] = self.trajectory.currentData()

        def started(key):
            self.started = key, action
            self.context.select_record(key)
            self.context.refresh()

        if not self.submit(lambda: self.desk.start(request), started):
            self.message.setText("正在刷新，请稍后重试。")
            self.message.show()

    def _show_record(self, record):
        self.status.setText(_status(record) if record else "尚未选择")
        old, self.detail = self.detail, QWidget()
        self.right.replaceWidget(old, self.detail)
        old.hide()
        old.deleteLater()
        layout = _stack(self.detail)
        if not record:
            layout.addWidget(_label("可在「实验记录库」导入外部资料或打开已保存记录。"
                                    "新运行的轨迹、评价、数据集与模型会关联到对应记录。", "muted", True))
            return
        if record.get("error"):
            layout.addWidget(_label(record["error"], "error", True))
        _, summary = _disclosure(layout, "展开来源、参数与指标")
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        summary.addLayout(grid)
        for i, (title, value) in enumerate(_summary(record)):
            grid.addWidget(_label(title, "muted"), i, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(_label(value, wrap=True), i, 1)
        summary.addWidget(_label("运行指标", "heading"))
        metrics = list(_metrics(record.get("results", {})))
        if not metrics:
            summary.addWidget(_label(("已关联轨迹，" if record.get("trajectory") else "") + "尚无评价或训练结果。", "muted", True))
        else:
            cards = QGridLayout()
            summary.addLayout(cards)
            for i, (title, value) in enumerate(metrics):
                card = QFrame()
                card.setStyleSheet("QFrame#metric {background:#f7f9fc; border-radius:7px}")
                card.setObjectName("metric")
                stack = _stack(card)
                stack.setContentsMargins(10, 10, 10, 10)
                stack.setSpacing(4)
                stack.addWidget(_label(value, "heading", True))
                stack.addWidget(_label(title, "muted", True))
                cards.addWidget(card, i // 2, i % 2)
        _episodes(summary, record)
        summary.addWidget(_label("离线评价与训练误差不能证明闭环或实体表现。", "muted", True))
        self._artifacts(summary, record)

    def _replay(self, record, rollout=False):
        self.window().show_replay(record["id"], rollout=rollout)

    def _artifacts(self, layout, record):
        layout.addWidget(_label("报告与产物", "heading"))
        folder = QPushButton("打开产物目录")
        key = record["id"]
        folder.clicked.connect(lambda: self.submit(lambda: self.desk.open_folder(key), lambda _: None))
        layout.addWidget(folder)
        if not record.get("artifacts"):
            return
        _, extra = _disclosure(layout, "详细路径与运行日志")
        for item in record["artifacts"]:
            url = item.get("url")
            promoted = url and url.rsplit("/", 1)[-1] in ("evaluation", "model", "training", "trajectory", "rollout", "import_report")
            if url:
                link = QPushButton(item["label"])
                product = url.rsplit("/", 1)[-1]
                if product not in ("trajectory", "rollout_trajectory"):
                    link.setObjectName("record_product_" + product)
                link.setStyleSheet("QPushButton {text-align:left; padding:2px; color:#b9185e; border:0; "
                                   "background:transparent} QPushButton:hover {text-decoration:underline}")
                link.clicked.connect(lambda checked=False, artifact=item: self.window().open_artifact(key, artifact))
                if promoted:
                    layout.insertWidget(layout.indexOf(folder), link)
                else:
                    extra.addWidget(link)
            if promoted or not url:
                extra.addWidget(_label(item["label"]))
            extra.addWidget(_label(item["path"], "muted", True))
