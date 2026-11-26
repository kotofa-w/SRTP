---
name: mujoco-studio-web
description: >-
  启动基于 MuJoCo Studio Web 架构的独立实时 3D 物理仿真与调参服务。支持在外部浏览器
  (如 Chrome / Edge) 中进行实时的三维仿真渲染、Dear ImGui 中文双语交互调参和毫秒级热重载 (Hot-Reload)。
  适用于在 Codex 等外部 Agent 中构建、调试和可视化 MuJoCo 物理场景。
metadata:
  publisher: google-robotics-community
  version: 1.0.5
---

# MuJoCo Studio Web 交互仿真工作流 (Codex 适配版)

本技能为 Codex 等 Agent 环境提供独立的 **MuJoCo Studio Web 3D 实时仿真与调参工作流**。通过本地启动 `studiod` 守护进程，并在外部浏览器中访问 `http://127.0.0.1:<端口>`（或配合 `--open_browser` 自动打开），实现无依赖于特定 IDE 侧边栏的交互式物理仿真。

> [!NOTE]
> **中文语言包与术语保留原则**:
> 启动提示提供中文，示例面板的固定说明与控件标签提供中英双语。中文标签采用抗锯齿 Noto Sans CJK 字形，标题与控件标签分级显示，面板宽度随浏览器视口收缩。MuJoCo 4.0.1 的 Python 主菜单、窗口与侧栏标题提供原生中英切换；C++ 面板内部控件保留英文。已在Windows MuJoCo 4.0.1中验证原生语言双向切换、菜单开关、暂停/继续及完全关闭补丁。

---

## 1. 核心工作空间结构 (Workspace Layout)

当你在某个工作空间目录 `<workspace_dir>` 启动仿真时，若目录下尚无文件，`studiod` 会自动生成初始脚手架模板：

```text
<workspace_dir>/
├── messages.py        # 共享数据契约: @dataclass(frozen=True) 的 Event 与 Snapshot
├── sim_plugin.py      # 仿真线程插件 (SimPlugin): 负责构建 MjSpec 场景、运行物理步进与控制器
├── viewer_plugin.py   # 视口线程插件 (ViewerPlugin): 基于 Dear ImGui 的中文交互控制面板
└── scene.xml          # (可选) 当执行固化 (Bake) 或传入既有 XML 模型时自动生成/加载
```

### 实时热重载 (Hot-Reload) 机制

脚手架只在空工作区生成。升级后，已有工作区可按需将新版模板的中文标签合并到自己的 `viewer_plugin.py`。

- **无需重启服务**：直接编辑并保存工作空间内的 `sim_plugin.py`、`viewer_plugin.py` 或 `scene.xml`，后台内核会自动捕捉变更并在保留当前仿真状态的前提下毫秒级重构场景。

---

## 2. 启动仿真服务 (启动与浏览器直连)

### 前置环境需求
- Python 3.11+
- 安装包含 `mujoco.studio` 的 MuJoCo 核心包：
  ```bash
  pip install --upgrade "mujoco>=4.0.1"
  ```

### Windows 双击开关

双击 `scripts/开启汉化.cmd` 或 `scripts/关闭汉化.cmd`，分别以原生汉化开启/关闭模式启动。无参数时使用 `%USERPROFILE%\mujoco_studio_default`，不会在技能脚本目录创建场景。示例面板语言开关仍独立保留。

支持沿用 `-WorkspaceDir`、`-Port`、`-NoBrowser`，例如：

```powershell
& "<skill_dir>/scripts/开启汉化.cmd" -WorkspaceDir "D:\仿真工程" -NoBrowser
```

PowerShell启动器也支持 `-Localization On` / `Off` / `Default`（默认保持调用者已有设置）。仅本次Python进程采用指定模式，退出或失败后恢复启动器环境；不修改用户/系统持久环境。

### 一键启动方式

- **Windows (PowerShell)**:
  ```powershell
  pwsh -File <skill_dir>/scripts/start-studiod.ps1 -WorkspaceDir <工作空间绝对路径>
  ```
- **Linux / WSL / macOS (Bash)**:
  ```bash
  bash <skill_dir>/scripts/start-studiod.sh <工作空间绝对路径>
  ```
- **直接通过 Python 命令启动**:
  ```bash
  python <skill_dir>/scripts/studiod.py --workspace_dir=<工作空间目录> --open_browser
  ```

启动后，控制台将输出格式化的中文横幅并自动唤起浏览器：
```text
====================================================================
  [MuJoCo Studio Web] 实时 3D 物理仿真服务已就绪
  * 3D WebViewer 界面: http://127.0.0.1:8080 (浏览器已自动打开)
  * 控制 API (Control):  http://127.0.0.1:8081
  * 仿真工作空间 (Workspace): D:\path\to\workspace
  * 实时热重载 (Hot-Reload): 已启用 (保存 Python/XML 实时生效)
====================================================================
```

---

## 3. 界面交互与调参指南 (UI Controls)

在浏览器中打开的 `WebViewer` 包含以下原生 Dear ImGui 交互面板（中英双语）：

主菜单末尾的语言项控制原生 Python 界面文字。设置进程环境变量 `MUJOCO_STUDIO_ZH=0` 可完全关闭原生补丁。其他 MuJoCo 版本会跳过该补丁并提示。

示例面板顶部的 **English only** 可即时隐藏中文，**Show Chinese** 可恢复双语。切换只影响示例面板文字，仿真和控件当前值保持有效。新启动的示例面板默认显示双语。

1. **随机种子 (Seed)**：调整初始随机数种子，重新初始化物理场景布局；
2. **投放高度 (Drop Height, m)**：动态调节被测试物体从空中自由下落的高度；
3. **物体尺寸 (Scale)**：实时缩放模型几何体（Geom）的物理尺度；
4. **重新投放 (Drop Again)**：立即触发重置事件，观察物理碰撞与稳定过程；
5. **运动状态监测**：实时显示当前物理时间戳 `t`，以及物体判定稳定静止 (Settled) 的耗时；
6. **固化场景 (Bake to scene.xml)**：
   - 当你在 Python 过程化建模中将物理参数、关节力矩调整到满意效果后，点击此按钮可将当前内存中的 MjSpec 一键导出为标准的 `scene.xml`，方便分享或嵌入到 LeRobot / ROS 等下游算法管线中。

---

## 4. 核心术语与开发规范 (Glossary)

- **`MjSpec`**：MuJoCo 3.x+ 引入的动态模型构建规范。在 `sim_plugin.py` 中通过 Python 对象直接增删 Body、Geom、Joint 和 Actuator，无需拼接字符串 XML。
- **`MjModel` / `MjData`**：由 `spec.compile()` 生成的底层静态计算图与动态物理状态容器。
- **`Step Control`**：物理步进调度。按空格键可暂停/恢复仿真，支持步长测量。
- **`Done means measured`**：在物理仿真评测中，务必在机械臂动作释放且物体稳定静止后进行物理坐标测量，不凭指令下发即判定成功。
