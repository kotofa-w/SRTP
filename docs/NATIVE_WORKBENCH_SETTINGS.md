# 原生工作台设置

在“退出实验台”上方选择齿轮“设置”。窄窗口沿用现有顶部导航，齿轮在“退出实验台”左侧，并支持键盘焦点。

- **图形渲染**仅影响工作台的采集和三维回看画面，不改场景、末端、采样、记录或训练参数。选择模式、点“保存设置”，完成录制并退出后，再重新启动工作台。设置页分别显示本次启动请求和最近实际检测的渲染器。首次打开三维视口前，启动请求并不是设备检测结果。
- **自动（系统选择）**沿用本机原有选卡行为。新安装默认 **自动（系统选择）**。**RTX 加速优先**请求桌面 OpenGL，显卡由 Windows 和驱动选择。是否实际使用 RTX 以视口报告为准，不更改系统显卡配置。
- **CPU 软件渲染（WSL）**使用原先 SRTP 的 WSL 环境，由 Mesa llvmpipe 生成实际 MuJoCo 三维画面，再由原生 Qt 显示。需要按[安装指南](INSTALL.md)准备可用的 WSL/SRTP 仿真环境。CPU 模式还需要 Mesa 软件 OpenGL 与下面的 Python 依赖；能找到 WSL 启动入口不代表已确认 CPU 画面。CPU 画面以 640×410 渲染，刷新通常较 RTX 慢。此选项不改变已有仿真进程的物理、采样或无界面相机后端。
- CPU 采集若出现画面停滞或来源换代，旧画面不能维持控制；渲染进程失败时会撤控并在本次运行切回原生三维，画面恢复后也需要手动取得控制。回看播放可跳过中间的三维显示帧，但会注明所显示的记录帧；暂停后回到精确的所选帧。CPU 三维回看失败仍可看顶视轨迹和曲线。
- **记录库**可关闭“启动时恢复上次选中的记录”；关闭后重开时不自动选回原记录，不删除记录或最近记录列表，也不改变本次的选择。
- **恢复默认**仅更改页面草稿，须再次保存。保存不会即时重建视口、启动仿真或使其运动；若录制尚未保存，请先完成该次录制。

## 可选：启用 WSL CPU 三维显示

默认不必安装这部分，原生自动/RTX 和原有训练入口不受影响。按安装说明选择 WSL 发行版。若使用非默认发行版，在启动 Windows 实验台前设置 `SRTP_WSL_DISTRO`；CPU 视口会与仿真使用同一个发行版。`LEKIWI_ROOT` 指向该发行版中已安装的 LeKiwi 源码，未配置时与仿真共用 `$HOME/projects/lekiwi`。从 Windows 启动时，非默认的 `LEKIWI_ROOT` 按[安装指南的 WSLENV 说明](INSTALL.md)传给同一发行版，不依赖交互式 Bash 配置。Windows 工程和临时模型文件由该发行版的 `wslpath` 解析，支持包含空格的 Windows 路径，不依赖固定挂载目录。

在上述发行版的 **WSL Bash** 中，确认 [基础安装](INSTALL.md)按所选目录完成。如环境还缺少 Mesa EGL 软件驱动，请按发行版安装；在本项目默认使用的 Ubuntu 24.04 中可运行 `sudo apt install libegl1 libgl1-mesa-dri`。再检查该 LeKiwi 环境能否导入 MuJoCo、OpenGL 和 OpenCV。以下两条安装命令按缺失的模块择一或分别运行，不需要全部复制：

```bash
lekiwi="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
"$lekiwi/.venv/bin/python" -c 'import mujoco, OpenGL, cv2; print(mujoco.__version__)'
# 只在 import OpenGL 失败时运行
uv pip install --python "$lekiwi/.venv/bin/python" PyOpenGL
# 只在 import cv2 失败时运行；已有任何可用 OpenCV 时跳过
uv pip install --python "$lekiwi/.venv/bin/python" opencv-python-headless==4.11.0.86
```

以能成功显示实际帧并在设置页读到 llvmpipe 为准。若驱动、发行版、依赖或版本不匹配，采集会安全撤控并回退原生三维；已有记录仍可看顶视与曲线。此设置只改变显示，不会自动取得控制或启动训练。需要 CPU 训练时请按[安装指南](INSTALL.md#4-可选完整依赖)单独配置。

### 界面示例

以下为当前原生 Qt 界面的离屏截图。记录、姿态、状态均是合成示例，不是 Windows 显卡实测、真实采集或训练成绩。

![设置入口与图形渲染模式](images/workbench/workbench-settings.png)

![CPU 三维采集视口的示例画面](images/workbench/workbench-capture-cpu.png)

![CPU 三维回看按实际显示的记录帧标记](images/workbench/workbench-playback-cpu.png)
