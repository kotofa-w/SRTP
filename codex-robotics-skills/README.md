# 🤖 Codex 机器人仿真与控制技能包 (Robotics Skills for Codex)

本技能包专为 **Codex** 等 AI Agent 环境制作。它将 Antigravity 官方 Robotics 插件的核心能力提取并全面适配：
- **替代方案落地**：将原版依赖特定 IDE 侧边栏的 3D 渲染，重构为通用的 **MuJoCo Studio Web 浏览器直连模式**（支持自动拉起浏览器，在 `http://127.0.0.1:<port>` 交互调参）。
- **中文语言包与术语保留**：启动提示和引导文档提供中文，示例 Dear ImGui 面板提供双语标签和提示，保留 `MuJoCo`, `Simulation`, `qpos`, `qvel`, `Actuator`, `Hot-Reload`, `MjModel`, `MjData`, `Bake` 等术语。1.0.5 为 MuJoCo 4.0.1 的 Python 主菜单和侧栏标题提供原生中英切换；C++ 面板内部控件仍为英文，语言双向切换、菜单与暂停/继续、关闭补丁后的原生界面均已实测。

---

## 📦 技能包目录结构

```text
codex-robotics-skills/
├── AGENTS_SNIPPET.md          # 可直接追加到 Codex AGENTS.md 的仿真规范
├── README.md                  # 本使用说明
└── skills/
    ├── mujoco-studio-web/     # [核心] 3D 实时仿真 Web 守护进程 (含中文语言包与自动开浏览器脚本)
    ├── mujoco-studio/         # MuJoCo Studio 架构、生命周期与消息协议规范
    ├── mujoco-python/         # MuJoCo Python (MjSpec, MjModel, MjData, 传感器) 规范
    ├── iteration/             # 机器人分阶段执行与客观物理度量准则 (Done means measured)
    ├── mujoco-rendering/      # 离屏相机渲染 (RGB, 深度, 分割掩码)
    └── motion-planning/       # 机械臂无碰撞路径规划算法库
```

---

## 🚀 一键安装到 Codex

### 方式 A: 复制到全局 Codex 技能目录 (推荐)

在 **Windows PowerShell** 中运行：
```powershell
# 1. 确保目标目录存在
New-Item -ItemType Directory -Force "$HOME\.codex\skills"

# 2. 复制所有技能
Copy-Item -Path ".\skills\*" -Destination "$HOME\.codex\skills\" -Recurse -Force

Write-Host "技能包已成功复制到 $HOME\.codex\skills\" -ForegroundColor Green
```

在 **Linux / WSL / macOS** 中运行：
```bash
mkdir -p ~/.codex/skills
cp -r ./skills/* ~/.codex/skills/
echo "技能包已成功复制到 ~/.codex/skills/"
```

### 方式 B: 复制到当前项目的本地 Codex 目录

如果仅希望在特定项目中使用：
```powershell
New-Item -ItemType Directory -Force ".\.codex\skills"
Copy-Item -Path ".\skills\*" -Destination ".\.codex\skills\" -Recurse -Force
```

---

## 🎮 使用与演示：启动 3D 仿真 WebViewer

### 1. 运行一键启动脚本

Windows 可直接双击 `skills/mujoco-studio-web/scripts/开启汉化.cmd` 或 `关闭汉化.cmd`。无参数时在用户目录的 `mujoco_studio_default` 工作区启动；需要自定工作区时可向CMD入口传 `-WorkspaceDir "D:\仿真工程"`。原生汉化开关仅作用于本次启动，示例面板仍保留独立语言按钮。
在任意命令行或由 Codex 调度运行：

- **Windows**:
  ```powershell
  pwsh -File "$HOME\.codex\skills\mujoco-studio-web\scripts\start-studiod.ps1" -WorkspaceDir "D:\你的仿真工程目录"
  ```
- **Linux / WSL / macOS**:
  ```bash
  bash ~/.codex/skills/mujoco-studio-web/scripts/start-studiod.sh /path/to/workspace
  ```

### 2. 浏览器实时 3D 观察
脚本会自动启动浏览器打开 `http://127.0.0.1:8080`（端口动态分配，控制台将输出明确链接）。

### 3. 中文双语交互面板

1.0.5 在主菜单末尾增加原生界面语言项；`MUJOCO_STUDIO_ZH=0` 可完全关闭原生补丁。示例面板仍保留独立开关，可通过顶部 **English only** 隐藏中文，点 **Show Chinese** 恢复双语。切换即时生效，仿真继续运行。面板使用抗锯齿中文字形，宽度随视口收缩。新版模板用于新建工作区，已有工作区可按需合并新版 `viewer_plugin.py` 的开关和布局改动。
在浏览器页面中，你将看到中文本地化的 Dear ImGui 交互面板：
- **随机种子 (Seed)**：调整初始状态
- **投放高度 (Drop Height)**：调节跌落/放置高度
- **物体尺寸 (Scale)**：缩放目标模型
- **固化为场景 (Bake to scene.xml)**：将调试完成的 MjSpec 导出为 XML 模型
- **状态监控**：实时展示运动中或稳定静止 (Settled) 状态

### 4. 实时热重载 (Hot-Reload)
直接修改工作空间内的 `sim_plugin.py`、`viewer_plugin.py` 或 `scene.xml` 并保存，仿真页面将在毫秒级内自动更新场景与物理状态，完全无需重启服务。
