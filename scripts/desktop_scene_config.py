"""Native scene/effector settings and the existing capture start controls."""
from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)


import desktop_tool_context  # provides the native extension path
from srtp_lekiwi.manual_routes import ROUTE_LABELS


SCENE_NAMES = {"push": "推物（80 mm 方块）", "grasp": "夹持（30 mm 方块）"}
DIMS = (
    ("width_m", "接触面宽度", " mm", .001, 1, 250, 2),
    ("height_m", "接触面高度", " mm", .001, 1, 250, 2),
    ("thickness_m", "板厚", " mm", .001, 0.1, 80, 2),
    ("mass_kg", "末端质量", " g", .001, 1, 1000, 2),
    ("friction", "滑动摩擦系数", "", 1, .001, 5, 3),
)
COMPLIANCE = (
    ("stiffness_n_m", "弹簧刚度", " N/m", 1, .1, 100_000, 2),
    ("damping_n_s_m", "阻尼", " N·s/m", 1, .01, 1000, 3),
    ("travel_m", "压缩行程限位", " mm", .001, .1, 60, 2),
)
FRICTION = (
    ("friction_spin", "扭转摩擦（模型值）", "", 1, 0, .2, 6),
    ("friction_roll", "滚动摩擦（模型值）", "", 1, 0, .1, 6),
)
VECTORS = (
    ("mount_xyz_m", "安装偏移", ("X", "Y", "Z"), " mm", .001, -150, 150, 3),
    ("mount_rpy_deg", "安装转角", ("横滚", "俯仰", "偏航"), " °", 1, -180, 180, 2),
    ("contact_center_m", "接触面中心", ("X", "Y", "Z"), " mm", .001, -180, 180, 3),
    ("tcp_offset_m", "TCP 偏移", ("X", "Y", "Z"), " mm", .001, -100, 100, 3),
    ("inertia_kg_m2", "主惯量", ("Iₓ", "Iᵧ", "I_z"), " ×10⁻⁶ kg·m²", 1e-6, .001, 20_000, 3),
)


def _text(text, style="muted"):
    label = QLabel(text)
    label.setObjectName(style)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _panel(title):
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(14, 12, 14, 12)
    layout.setSpacing(8)
    layout.addWidget(_text(title, "heading"))
    return frame, layout


def _form(layout):
    form = QFormLayout()
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setHorizontalSpacing(14)
    form.setVerticalSpacing(7)
    layout.addLayout(form)
    return form


def _button(text, *, style="compact"):
    button = QPushButton(text)
    button.setObjectName(style)
    button.setAutoDefault(False)
    button.setDefault(False)
    return button


class SceneConfiguration(QDialog):
    """Edits a draft; only the capture page can explicitly commit it."""
    apply_requested = Signal(str, object)
    route_requested = Signal(object)

    def __init__(self, capture, starts_widget, tool_api):
        super().__init__(capture)
        self.tool_api = tool_api
        self.setWindowTitle("场景与末端")
        self.setObjectName("sceneConfiguration")
        self.setModal(True)
        self.setMinimumSize(500, 410)
        screen = self.screen().availableGeometry()
        self.resize(min(660, max(500, screen.width() - 80)), min(690, max(410, screen.height() - 70)))
        self.applying = False
        self.can_apply = False
        self.configured_tool = None
        self.base_tool = None
        self.draft_values = {}
        self.push_draft_name = "claw"
        self.mode_at_open = "push"
        self.fields = {}
        self.units = {}
        self.initial_display = {}

        body = QVBoxLayout(self)
        body.setContentsMargins(18, 16, 18, 16)
        body.setSpacing(10)
        body.addWidget(_text("场景与末端", "pageTitle"))
        self.current = _text("")
        body.addWidget(self.current)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setStyleSheet("""
QTabWidget::pane { border:1px solid #dfe2e6; border-radius:8px; background:#f7f9fc; }
QTabBar::tab { background:#edf3f9; border:1px solid #dfe2e6; padding:8px 15px; margin-right:4px; }
QTabBar::tab:selected { border-top:3px solid #df357e; background:white; font-weight:600; }
""")
        body.addWidget(self.tabs, 1)

        self.effector_tab = QWidget()
        form_layout = QVBoxLayout(self.effector_tab)
        form_layout.setContentsMargins(9, 9, 9, 7)
        self.tabs.addTab(self.effector_tab, "末端配置")
        scroll = QScrollArea()
        scroll.setObjectName("sceneConfigurationScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        form_layout.addWidget(scroll)
        sheet = QWidget()
        scroll.setWidget(sheet)
        column = QVBoxLayout(sheet)
        column.setContentsMargins(0, 0, 7, 0)
        column.setSpacing(9)
        selector, select_box = _panel("选用场景与末端")
        selection = _form(select_box)
        self.scene_choice = QComboBox()
        self.scene_choice.setAccessibleName("仿真场景")
        for slug, name in SCENE_NAMES.items():
            self.scene_choice.addItem(name, slug)
        selection.addRow("场景", self.scene_choice)
        self.tool_choice = QComboBox()
        self.tool_choice.setAccessibleName("仿真末端")
        selection.addRow("末端", self.tool_choice)
        self.chooser_note = _text("")
        select_box.addWidget(self.chooser_note)
        column.addWidget(selector)
        self.oem_note = _text(
            "原装夹爪保留上游几何和物理参数，不用推板的宽度、质量或接触面积来代替。")
        column.addWidget(self.oem_note)

        self.shape_panel, shape = _panel("尺寸、质量与接触")
        self.contact_area = _text("")
        shape.addWidget(self.contact_area)
        self.contact_normal = _text("")
        shape.addWidget(self.contact_normal)
        primary = _form(shape)
        for field in DIMS:
            self._scalar(primary, field)
        column.addWidget(self.shape_panel)

        self.compliance_panel, compliance = _panel("顺应接触")
        compliance.addWidget(_text("压缩沿接触面法线；这是带行程限位的弹簧阻尼，不是材料形变。"))
        compliant = _form(compliance)
        for field in COMPLIANCE:
            self._scalar(compliant, field)
        column.addWidget(self.compliance_panel)

        self.advanced_toggle = _button("展开安装姿态、TCP 和惯量")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        column.addWidget(self.advanced_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.advanced_panel, advanced = _panel("安装与补充物理参数")
        advanced.addWidget(_text("安装偏移和转角相对腕部法兰。接触面中心及 TCP 偏移使用末端局部坐标。"))
        self.auto_inertia = QCheckBox("由板尺寸与质量自动计算惯量")
        self.auto_inertia.setAccessibleName("自动计算主惯量")
        advanced.addWidget(self.auto_inertia)
        other = _form(advanced)
        for field in FRICTION:
            self._scalar(other, field)
        for vector in VECTORS:
            self._vector(other, vector)
        # In the phase-one GUI calibration remains visible without changing policy behavior.
        self.calibration = _text("")
        advanced.addWidget(self.calibration)
        column.addWidget(self.advanced_panel)
        column.addStretch()
        self.advanced_panel.hide()
        self.auto_inertia.toggled.connect(self._inertia_state)

        self.starts_tab = QWidget()
        positions = QVBoxLayout(self.starts_tab)
        positions.setContentsMargins(12, 12, 12, 12)
        positions.addWidget(starts_widget)
        starts_widget.show()
        positions.addStretch()
        self.tabs.addTab(self.starts_tab, "初始位置")

        self.route_tab = QWidget()
        route_layout = QVBoxLayout(self.route_tab)
        route_layout.setContentsMargins(12, 12, 12, 12)
        panel, contents = _panel("手工示范参考路线")
        self.route_choice = QComboBox()
        self.route_choice.setAccessibleName("手工示范参考路线")
        for key, text in ROUTE_LABELS.items():
            self.route_choice.addItem(text, key)
        _form(contents).addRow("路线预设", self.route_choice)
        contents.addWidget(_text("青线和终点圈仅供手动对照，不会改变场景、控制或评分。"))
        contents.addWidget(_text("打开仿真后可预览；开始录制时以方块中心为起点，沿世界 X 正方向冻结路线。"))
        self.route_current = _text("")
        contents.addWidget(self.route_current)
        self.route_apply = _button("应用路线", style="primary")
        self.route_apply.clicked.connect(lambda: self.route_requested.emit(self.route_choice.currentData()))
        contents.addWidget(self.route_apply, 0, Qt.AlignmentFlag.AlignLeft)
        route_layout.addWidget(panel)
        route_layout.addStretch()
        self.tabs.addTab(self.route_tab, "录制路线")

        self.hint = _text("")
        body.addWidget(self.hint)
        self.feedback = _text("", "notice")
        self.feedback.hide()
        body.addWidget(self.feedback)
        footer = QHBoxLayout()
        self.reset = _button("还原未应用修改")
        self.reset.clicked.connect(self.reset_draft)
        footer.addWidget(self.reset)
        footer.addStretch()
        self.close_button = _button("关闭")
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.close_button)
        self.apply_button = _button("应用配置", style="primary")
        self.apply_button.setAccessibleName("应用场景与末端配置")
        self.apply_button.clicked.connect(self.apply_draft)
        footer.addWidget(self.apply_button)
        body.addLayout(footer)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.scene_choice.currentIndexChanged.connect(self._scene_changed)
        self.tool_choice.currentIndexChanged.connect(self._tool_changed)

    def _scalar(self, form, field):
        key, label, suffix, scale, low, high, decimals = field
        widget = self._spin(key, label, suffix, scale, low, high, decimals)
        form.addRow(label, widget)

    def _vector(self, form, field):
        key, label, axes, suffix, scale, low, high, decimals = field
        holder = QWidget()
        vectors = QVBoxLayout(holder)
        vectors.setContentsMargins(0, 0, 0, 0)
        vectors.setSpacing(4)
        for i, axis in enumerate(axes):
            row = QHBoxLayout()
            axis_label = _text(axis)
            axis_label.setMinimumWidth(36)
            row.addWidget(axis_label)
            row.addWidget(self._spin(f"{key}.{i}", f"{label} {axis}", suffix, scale, low, high, decimals), 1)
            vectors.addLayout(row)
        form.addRow(label, holder)

    def _spin(self, key, label, suffix, scale, low, high, decimals):
        spin = QDoubleSpinBox()
        spin.setObjectName("sceneParameter_" + key.replace(".", "_"))
        spin.setAccessibleName(label + suffix)
        spin.setKeyboardTracking(False)
        spin.setDecimals(decimals)
        spin.setRange(low, high)
        spin.setSuffix(suffix)
        spin.setSingleStep(1 if high - low > 20 else .01 if high > 1 else .001)
        spin.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        spin.valueChanged.connect(self._render_physics)
        self.fields[key] = spin
        self.units[key] = scale
        return spin

    def _tab_changed(self, index):
        edit_tool = index == 0
        self.apply_button.setVisible(edit_tool)
        self.reset.setVisible(edit_tool)
        self.hint.setVisible(edit_tool and bool(self.hint.text()))

    def set_context(self, *, allowed, reason):
        self.can_apply = allowed
        self.hint.setText(reason)
        self.hint.setVisible(self.tabs.currentIndex() == 0 and bool(reason))
        self.apply_button.setEnabled(allowed and not self.applying)

    def set_route_context(self, current, allowed, reason="", *, reset=False):
        if reset:
            index = self.route_choice.findData(current)
            self.route_choice.setCurrentIndex(max(0, index))
        self.route_choice.setEnabled(allowed)
        self.route_apply.setEnabled(allowed)
        self.route_current.setText("当前已用：" + ROUTE_LABELS.get(current, ROUTE_LABELS[None])
                                   + ("。 " + reason if reason else "。"))

    def show_feedback(self, text="", *, error=False):
        self.feedback.setObjectName("error" if error else "notice")
        self.feedback.style().unpolish(self.feedback)
        self.feedback.style().polish(self.feedback)
        self.feedback.setText(text)
        self.feedback.setVisible(bool(text))

    def set_applying(self, active):
        self.applying = active
        self.apply_button.setEnabled(self.can_apply and not active)
        self.close_button.setEnabled(not active)
        self.reset.setEnabled(not active)
        self.tabs.setEnabled(not active)

    def reject(self):
        if not self.applying:
            super().reject()

    def prepare(self, mode, configured_tool):
        self.mode_at_open = mode
        self.configured_tool = self.tool_api.resolve_tool(configured_tool)
        shown = self.configured_tool if mode == "push" else self.tool_api.resolve_tool("claw")
        self.current.setText(f"当前设置：{SCENE_NAMES[mode]} · {self.tool_api.tool_label(shown)}")
        self.reset_draft()
        self.tabs.setCurrentIndex(0)
        self._tab_changed(0)
        self.show_feedback()

    def reset_draft(self):
        self.draft_values = {}
        self.base_tool = None
        self.push_draft_name = self.configured_tool.name
        with QSignalBlocker(self.scene_choice):
            self.scene_choice.setCurrentIndex(self.scene_choice.findData(self.mode_at_open))
        self._scene_changed()
        self.show_feedback()

    def _remember_fields(self):
        if self.base_tool and self.base_tool.name != "claw":
            self.draft_values[self.base_tool.name] = (
                {key: spin.value() for key, spin in self.fields.items()}, self.auto_inertia.isChecked())

    def _scene_changed(self):
        self._remember_fields()
        push = self.scene_choice.currentData() == "push"
        name = self.push_draft_name if push else "claw"
        with QSignalBlocker(self.tool_choice):
            self.tool_choice.clear()
            for tool in self.tool_api.tool_names() if push else ("claw",):
                self.tool_choice.addItem(self.tool_api.tool_label(tool), tool)
            self.tool_choice.setCurrentIndex(max(0, self.tool_choice.findData(name)))
        self.tool_choice.setEnabled(push)
        self.chooser_note.setText("更改仅在应用后生效，不会自动启动仿真。"
                                  if push else "夹持使用经过验证的原装夹爪；推板只用于推物。")
        self._load_tool()

    def _tool_changed(self):
        self._remember_fields()
        if self.scene_choice.currentData() == "push":
            self.push_draft_name = self.tool_choice.currentData() or "claw"
        self._load_tool()

    def _load_tool(self):
        name = self.tool_choice.currentData()
        if not name:
            return
        self.base_tool = self.configured_tool if name == self.configured_tool.name else self.tool_api.resolve_tool(name)
        spec, profile = self.base_tool, self.base_tool.profile
        custom = profile.family != "oem"
        self.oem_note.setVisible(not custom)
        self.shape_panel.setVisible(custom)
        self.compliance_panel.setVisible(custom and profile.compliance is not None)
        self.advanced_toggle.setVisible(custom)
        self._toggle_advanced(self.advanced_toggle.isChecked())
        if not custom:
            return
        values = {key: getattr(spec, key) for key, *_ in DIMS}
        for key, *_ in FRICTION:
            values[key] = getattr(profile, key)
        if profile.compliance is not None:
            values.update({key: getattr(profile.compliance, key) for key, *_ in COMPLIANCE})
        mass = spec.mass_kg / 12
        w, h, t = spec.width_m, spec.height_m, spec.thickness_m
        automatic = (mass * (w*w + h*h), mass * (t*t + h*h), mass * (t*t + w*w))
        for key, *_ in VECTORS:
            for i, number in enumerate(getattr(profile, key) if key != "inertia_kg_m2" else
                                       profile.inertia_kg_m2 or automatic):
                values[f"{key}.{i}"] = number
        self.initial_display = {}
        for key, value in values.items():
            control = self.fields[key]
            with QSignalBlocker(control):
                control.setValue(value / self.units[key])
            self.initial_display[key] = control.value()
        draft, auto = self.draft_values.get(name, ({}, profile.inertia_kg_m2 is None))
        for key, value in draft.items():
            with QSignalBlocker(self.fields[key]):
                self.fields[key].setValue(value)
        self.auto_inertia.setChecked(auto)
        self._inertia_state(auto)
        self.calibration.setText(f"标定参考伸距：{spec.control.reach_m * 1000:.0f} mm（只读）。"
                                 "更改接触面后，请单独复核控制标定。")
        self._render_physics()

    def _toggle_advanced(self, opened):
        self.advanced_toggle.setText("收起安装姿态、TCP 和惯量" if opened else "展开安装姿态、TCP 和惯量")
        self.advanced_panel.setVisible(bool(opened and self.base_tool and self.base_tool.profile.family != "oem"))

    def _inertia_state(self, auto):
        for i in range(3):
            self.fields[f"inertia_kg_m2.{i}"].setEnabled(not auto)
        self._render_physics()

    def _render_physics(self, *_):
        if not self.base_tool or self.base_tool.profile.family == "oem":
            return
        w, h, t, mass = (self.fields[key].value() * self.units[key]
                         for key in ("width_m", "height_m", "thickness_m", "mass_kg"))
        area = self.fields["width_m"].value() * self.fields["height_m"].value() / 100
        self.contact_area.setText(f"矩形名义接触面积：{area:.2f} cm²（宽度 × 高度）。")
        angles = tuple(self.fields[f"mount_rpy_deg.{i}"].value() for i in range(3))
        vector = self.tool_api.contact_normal_wrist(self.base_tool, angles)
        formatted = "，".join(f"{v:+.3f}" if abs(v) >= .0005 else "0.000" for v in vector)
        self.contact_normal.setText(f"接触面外法向（腕部坐标 X、Y、Z）：({formatted})")
        if self.auto_inertia.isChecked():
            inertia = (mass / 12 * (w*w + h*h), mass / 12 * (t*t + h*h), mass / 12 * (t*t + w*w))
            for i, value in enumerate(inertia):
                key = f"inertia_kg_m2.{i}"
                with QSignalBlocker(self.fields[key]):
                    self.fields[key].setValue(value / self.units[key])

    def _field_value(self, key):
        spin = self.fields[key]
        spin.interpretText()
        return spin.value() * self.units[key]

    def _changed_value(self, key):
        current = self._field_value(key)
        return current if self.fields[key].value() != self.initial_display[key] else None

    def _draft_tool(self):
        spec, profile = self.base_tool, self.base_tool.profile
        if profile.family == "oem":
            return spec
        # Keep original SI values exactly when the displayed rounding wasn't edited.
        dimensions = {name: getattr(spec, name) for name, *_ in DIMS}
        changes = {name: value for name in dimensions if (value := self._changed_value(name)) is not None}
        dimensions.update(changes)
        custom = {}
        for name, *_ in FRICTION:
            if (value := self._changed_value(name)) is not None:
                custom[name] = value
        for name, *_ in VECTORS:
            if name == "inertia_kg_m2" and self.auto_inertia.isChecked():
                if profile.inertia_kg_m2 is not None:
                    custom[name] = None
                continue
            changes = [self._changed_value(f"{name}.{i}") for i in range(3)]
            values = getattr(profile, name)
            if name == "inertia_kg_m2" and values is None:
                custom[name] = [self._field_value(f"{name}.{i}") for i in range(3)]
            elif any(value is not None for value in changes):
                custom[name] = [old if new is None else new for old, new in zip(values, changes)]
        if profile.compliance:
            changes = {name: value for name, *_ in COMPLIANCE if (value := self._changed_value(name)) is not None}
            if changes:
                custom["compliance"] = {name: changes.get(name, getattr(profile.compliance, name))
                                        for name, *_ in COMPLIANCE}
        return self.tool_api.configure_tool(spec.name, dimensions=dimensions, profile_updates=custom,
                                            base=spec)

    def apply_draft(self):
        if not self.can_apply or self.applying:
            return
        mode = self.scene_choice.currentData()
        try:
            spec = self._draft_tool().to_dict() if mode == "push" else None
        except (ValueError, TypeError) as exc:
            problem = str(exc)
            label = {"Principal inertias must be positive and satisfy the triangle bound":
                     "三个主惯量必须为正，最大值不能超过另外两项之和。"
                     }.get(problem, problem)
            self.show_feedback("未应用配置 · " + label, error=True)
            self.feedback.setToolTip(problem)
            return
        self.apply_requested.emit(mode, spec)
