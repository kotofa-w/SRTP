# ROS 2 使用入口

## 环境与位置

- Ubuntu：现有 `Ubuntu-24.04`（WSL2），用户 `kotofa`。用户已确认以 24.04 作为项目环境基线，不新增 Ubuntu 22.04。
- 发行版存储：`D:/Agent/Chatgpt/工作空间迁移/work/archive-route/wsl/Ubuntu`。这是已有共享环境，不移动或注销它。
- ROS 2：Jazzy，Linux 内路径 `/opt/ros/jazzy`，实际随上述 Ubuntu 存在 D 盘。
- 系统语言：`zh_CN.UTF-8`；中文语言包与 Noto CJK 字体。ROS 命令和部分工具仍显示英文，不保证完整汉化。

## 打开终端

在 Windows Terminal 或 PowerShell 执行：

```powershell
wsl -d Ubuntu-24.04 -u kotofa
```

新建交互式 Bash 会自动加载 ROS 2。若当前终端尚未加载，执行：

```bash
source /opt/ros/jazzy/setup.bash
ros2 --help
```

## 通信示例

打开两个 Ubuntu 终端，第一个执行：

```bash
ros2 run demo_nodes_cpp talker
```

第二个执行：

```bash
ros2 run demo_nodes_py listener
```

用 `Ctrl+C` 结束。实际安装验证记录见 `evidence/ros2-install/verify.log` 和发布／订阅日志，以状态文件记录的结果为准。

## 图形界面边界

已安装桌面版 ROS 软件包，包含 RViz 与 rqt；这不等于安装完整 Ubuntu 桌面。现有 Ubuntu 已迁移至 WSL2，最近检查的内核为 `6.18.54.1-microsoft-standard-WSL2`；WSLg 目录存在，`DISPLAY=:0`、`WAYLAND_DISPLAY=wayland-0`。

MuJoCo 的 WSLg 窗口与 LeKiwi 物理演示已于 11 月 16 日通过；RViz/rqt 窗口和渲染仍未验证。需要相应工具时再做有界检查，无需重复转换 WSL 或另装 Ubuntu 22.04/X Server。ROS 发布／订阅已于 11 月 16 日迁移后复验通过，新增证据见 `evidence/lekiwi/ros-communication.log`、`ros-talker.log`、`ros-listener.log`；11 月 12 日原始记录仍保留。

## 安装与来源

- 官方版本对应：[ROS 2 Jazzy Ubuntu 安装说明](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html)。
- 软件源使用清华 ROS 2 镜像，保留 ROS 签名校验；密钥从中科大 rosdistro 镜像取得，指纹 `C1CF 6E31 E6BA DE88 68B1 72B4 F42E D6FB AB17 C654`。
- 安装脚本 `scripts/install-ros2.sh`，日志和依赖计划位于 `evidence/ros2-install/`。重跑前先确认无 apt/dpkg 进程且检查已有安装结果。
