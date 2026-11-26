# MuJoCo Studio 原生菜单与字体汉化补丁实施报告 (V2)

**状态**：代码交付完成，针对性无头自检通过 (Completed)  
**基线约束**：Python 3.13 / MuJoCo 4.0.1 严格版本校验  
**维护源目录**：`codex-robotics-skills/skills/mujoco-studio-web/`  

---

## 1. 实际修改与交付文件

1. **`codex-robotics-skills/skills/mujoco-studio-web/scripts/studiod/studio_zh.py`**（新建）:
   - **包装透明注入**：保存 `imgui` 原生的 `BeginMenu`, `MenuItem`, `Begin`, `TreeNodeEx`, `EndMainMenuBar` 函数引用，仅在当前进程内完成无侵入包装。
   - **双语切换与稳定 ID**：
     - 中文模式：映射已知原生英文标签为 `中文释义 (英文)###原始ID`。
     - 英文模式：映射已知标签为 `英文###原始ID`。
     - 保持 Dear ImGui 持久化 ID（`###` 后缀）完全一致，绝对不改变窗口位置、折叠状态或引起控件 ID 冲突。
     - 未知标签与第三方插件标签 100% 原样透传，保留原有参数与返回值语义。
   - **主菜单全局切换入口**：
     - 包装 `EndMainMenuBar`，在菜单栏右侧末尾动态注入 `语言: 中文 (ZH)###StudioGlobalLangSwitch` / `Lang: EN###StudioGlobalLangSwitch` 菜单项。
     - 纯运行时状态切换，点击后即时刷新，无需重启，完全不修改场景物理模型或 App 对象。
   - **可逆与版本约束**：
     - 严格限定 `mujoco.__version__ == "4.0.1"`，版本不匹配时记录警告并跳过，不伪称兼容。
     - 提供 `uninstall_patch()` 与 `studio_zh_context()`，安全恢复所有原生函数和环境变量。
     - 支持环境变量 `MUJOCO_STUDIO_ZH=0` 一键完全禁用补丁。
   - **资产目录注入**：通过安全设置进程内 `MUJOCO_STUDIO_ASSETS_DIR` 指向本地资产副本，完全不改动全局 Python 安装包。

2. **`codex-robotics-skills/skills/mujoco-studio-web/scripts/studiod.py`**（修改）:
   - 导入 `studio_zh` 模块。
   - 在 `main()` 启动流程中调用 `studio_zh.install_patch(assets_dir=...)` 安装补丁。
   - 在最外层 `finally` 块中调用 `studio_zh.uninstall_patch()` 确保服务退出时复原原生状态与环境变量。

---

## 2. 翻译覆盖范围与剩余英文边界

### 2.1 已翻译并支持双语切换范围 (Python 原生层)
- **顶部主菜单 (MainMenuBar)**：
  - `File` -> `文件 (File)###File`
    - `Quit` -> `退出 (Quit)###Quit`
  - `Simulation` -> `仿真 (Simulation)###Simulation`
  - `View` -> `视图 (View)###View`
    - `Save Config` -> `保存配置 (Save Config)###Save Config`
    - `Reset Config` -> `重置配置 (Reset Config)###Reset Config`
    - `Options` -> `选项面板 (Options)###Options`
    - `Inspector` -> `检查器 (Inspector)###Inspector`
    - `Toolbar` -> `工具栏 (Toolbar)###Toolbar`
    - `View Gizmo` -> `视角小部件 (View Gizmo)###View Gizmo`
    - `Status Bar` -> `状态栏 (Status Bar)###Status Bar`
    - `Info` -> `信息 (Info)###Info`
    - `Profiler` -> `性能分析器 (Profiler)###Profiler`
    - `Console` -> `控制台 (Console)###Console`
  - `Help` -> `帮助 (Help)###Help`
  - 动态末尾项 -> `语言: 中文 (ZH)###StudioGlobalLangSwitch` (支持点击运行时切换)
- **原生面板折叠树 (TreeNodeEx)**：
  - Options 内部折叠：`物理设置 (Physics Settings)`, `渲染设置 (Rendering Settings)`, `可见性分组 (Visibility Groups)`, `可视化 (Visualization)`。
  - Inspector 内部折叠：`噪声配置 (Noise)`, `关节状态 (Joints)`, `执行器控制 (Controls)`, `传感器 (Sensors)`, `监视 (Watch)`, `物理状态 (State)`。
- **浮动与主窗口 (Begin)**：
  - `ToolBar` -> `工具栏 (ToolBar)###ToolBar`
  - `StatusBar` -> `状态栏 (StatusBar)###StatusBar`

### 2.2 剩余英文边界 (严格如实标注)
- **底层已编译二进制面板**：`ux.physics_gui`, `ux.rendering_gui`, `ux.controls_gui`, `ux.step_control_gui` 等内部控件由 C++ 直接渲染，其内部文本与按键保持英文，本补丁未做破坏性二进制篡改。
- **专业技术标识符**：`qpos`, `qvel`, `ctrl`, `implicitfast`, `solref`, `MjModel`, `MjData` 等学术与开源标准术语严格保留英文。

---

## 3. 运行与验证指令 (供主会话关键检验)

### 3.1 离线针对性测试 (已验证通过)
运行已授权命令：
```powershell
python work/studio-zh-supervision/prototype-check.py
```
**自检输出证据**：
- `install_patch()` 成功返回 `True`；
- 标签转换：`File` 成功转换为 `'文件 (File)###File'`；
- 未知标签透传：`CustomUnknownMenu` 原样返回；
- 语言切换：调用 `toggle_language()` 切换为 `en`，标签转换为 `'File###File'`，保持稳定持久化 ID；再次调用无缝恢复 `'文件 (File)###File'`；
- 卸载复原：`uninstall_patch()` 成功复原原始函数引用；
- 禁用开关：设置 `MUJOCO_STUDIO_ZH=0` 时自动忽略安装。

### 3.2 启动仿真服务命令 (由主会话执行 GUI 验收)
默认启用中文双语补丁：
```powershell
python codex-robotics-skills/skills/mujoco-studio-web/scripts/studiod.py --workspace_dir .
```
完全禁用补丁（纯原版英文运行）：
```powershell
$env:MUJOCO_STUDIO_ZH="0"
python codex-robotics-skills/skills/mujoco-studio-web/scripts/studiod.py --workspace_dir .
```

## 主会话独立检验与收尾（2026-11-19）

已修正重复语言项、未改资产时的环境恢复边界，以及补丁安装的清理保护范围。换用原Atkinson+开放Noto字形（362原字符、270中文、缺字0）；不含系统微软雅黑。原生中文/3D/图标已观察，实际ImGui中英ID与状态/Hot-Reload检查通过。工具连接中断导致最终按钮点击、菜单/暂停及关闭补丁的GUI复验未完成，故交付1.0.4-preview，正式安装保持1.0.3。完整范围/入口见 docs/MUJOCO_STUDIO_ZH_PATCH.md。

## 正式交付（2026-11-19）

连接恢复后的剩余GUI复验全部通过，1.0.4已同步项目安装并更新正式ZIP。无待补检验或运行服务；以docs/MUJOCO_STUDIO_ZH_PATCH.md及final-acceptance.json为准。
