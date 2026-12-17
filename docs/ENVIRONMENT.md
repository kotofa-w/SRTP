# LeKiwi 环境与运行参考

首次安装见 [从零安装](INSTALL.md)。物理层可在 Ubuntu 24.04 的 WSL2 或原生 Linux 运行。Windows 原生界面将物理步进放在 WSL 中；以下 LeKiwi 命令直接调用 MuJoCo，不依赖 ROS 2，也不代表真实硬件已经连接。

| 内容 | 默认值与来源 |
| --- | --- |
| Windows 工作台依赖 | Python 3.13 x64 与 [requirements-desktop.txt](../scripts/requirements-desktop.txt) |
| Linux 物理依赖 | Python 3.12、MuJoCo 3.3.6，见上游根锁文件 |
| LeKiwi 上游提交 | `32cf6a69eb320cc22620cdaa529e35f20fc12b1f` |
| LeKiwi 上游与虚拟环境 | `LEKIWI_ROOT`，默认 `~/projects/lekiwi`，解释器为其中的 `.venv/bin/python` |
| SRTP 运行与数据 | `SRTP_LEKIWI_ROOT`，默认 `~/projects/srtp-lekiwi`，新产物存到 `runs/` |
| 可选训练 | CPU 或 NVIDIA CUDA，LeRobot 0.4.0；各报告的设备、软件与数据口径以对应实验为准 |

`run-lekiwi.sh` 将项目的 `extension/` 同步到 WSL/Linux 运行目录，让解释器一致地加载该副本。修改请写回源码，勿改运行副本。若已有上游仓库与固定提交不符，安装会停止；可另设一个 `LEKIWI_ROOT` 而不覆盖已有仓库。

## 在 Ubuntu 终端运行

从当前项目根目录执行。以下命令会新建输出目录：

```bash
bash scripts/smoke-lekiwi.sh
bash scripts/run-lekiwi.sh viewer --seconds 10
out=$(mktemp -d)
bash scripts/run-lekiwi.sh push --output "$out/push"
bash scripts/run-lekiwi.sh teleop --input terminal --record "$out/manual.npz"
```

`viewer` 和终端遥操作的窗口显示需要本地桌面或 WSLg，`smoke-lekiwi.sh` 不需要桌面。焦点留在终端：`WASD` 平移，`Z/X` 旋转；`G/T` 肩部水平，`Y/H` 肩部升降，`U/J` 肘部，`I/K` 腕部屈伸，`O/L` 腕部旋转，`P/;` 夹爪；`R/F` 调底盘速度，空格停轮，`Q` 保存退出。另有 `--input window` 使用窗口回调。终端模式必须有 TTY；异常强制关闭不保证保存数据。

## 安装复现与代理

物理依赖和学习依赖分开。首次先跑 `bash scripts/setup-lekiwi.sh`；需要导出、训练或 Rerun 预览时再按[可选依赖](INSTALL.md#4-可选完整依赖)配置。通过 `SRTP_PROXY_PORT` 可对一次安装进程指向自己的 Windows 宿主代理端口，以网络配置为准；仓库不提供默认宿主代理。

## 已有证据的边界

历史证据包括 [固定场景脚本推物](../evidence/lekiwi/pushing.json)、[状态桥接](../evidence/lekiwi/bridge-smoke.json)、[训练重载](../evidence/lekiwi/training_metrics.json)；它们证明对应场景和链路运行，不代表实体、训练策略成功率或新电脑的图形环境。桥接依旧只监听本机，在 Ubuntu 终端可选择限时运行：

```bash
out=$(mktemp -d)
bash scripts/run-lekiwi.sh host --cmd-port 15555 --obs-port 15556 --seconds 30 --output "$out/bridge"
```

官方客户端须设置 `cameras={}`，端口字段为 `port_zmq_cmd`、`port_zmq_observations`。这是仿真桥接，不连接实体硬件。[其他实验入口](AUTOMATION_INTERFACES.md) · [当前状态](../02_STATUS.md)。
