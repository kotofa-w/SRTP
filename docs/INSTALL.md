# 从零安装 SRTP

源码与小型复验资料不依赖维护者的盘符、用户目录、代理或私人运行记录。先跑一次不需要显卡的仿真，再按需配置界面和训练；复验样本仅供研究命令行使用，不是安装依赖，也不是工作台导入包。

| 你要做什么 | 最少环境 |
| --- | --- |
| 无界面运行物理仿真、跑控制检查和推物 | Ubuntu 24.04 x86-64（WSL2 或 Linux）；无需 Windows Python、CUDA、ROS 2 |
| Windows 原生实验台、点动、录像和回看 | WSL2 Ubuntu 24.04，加 Windows x64 Python 3.13 / Qt |
| V28 网页实时预览 | 上述 WSL 物理环境，另需 WSL 端 Rerun 大依赖和首次联网下载网页资源 |
| 导出 LeRobot 数据、训练与加载模型 | WSL/Linux 端选 CPU 或 NVIDIA CUDA；另需系统 FFmpeg |

## 1. 获取源代码

从 [仓库首页](https://github.com/kotofa-w/SRTP) 选择 **Code → Download ZIP** 并完整解压，或用 Git 克隆。安装脚本本身不依赖 SRTP 的 `.git` 目录。Windows 版需要将仓库解压到 Windows 本地磁盘的可写目录，不要直接在压缩包内运行。

```bash
git clone https://github.com/kotofa-w/SRTP.git
cd SRTP
```

## 2. 无界面验证（WSL Bash 或 Linux）

Windows 要先装 [WSL2](https://learn.microsoft.com/windows/wsl/install)，在 PowerShell 运行 `wsl --install -d Ubuntu-24.04`，按提示重启并初始化 Ubuntu 用户。`wsl --list --verbose` 应显示对应发行版使用版本 2。以下命令在 **Ubuntu Bash** 中运行，先 `cd` 到解压或克隆后的 SRTP 目录。Windows 本地盘在 WSL 中通常映射到 `/mnt/<盘符>/`，不确定时在 Windows 使用 `wsl.exe --exec wslpath -a "C:/你解压的目录/SRTP-main"` 查出对应路径。

```bash
sudo apt update
sudo apt install -y git curl ca-certificates libgl1 libegl1 libglfw3
bash scripts/setup-lekiwi.sh
bash scripts/smoke-lekiwi.sh
```

安装使用公开 Ekumen-OS/LeKiwi 的固定提交和上游锁文件中的基础版本。没有 `uv` 时会从 Astral 官方安装 `uv`；已有可用版本直接复用。仿真数据默认写到 **自己的** `~/projects/srtp-lekiwi/runs/`。检查脚本不启动查看器，在新的 `public-smoke-…` 下输出控制和推物报告，可重复执行，不覆盖之前的结果。这里不是实体机器人测试。

路径需要调整时，在 Linux/WSL 环境中用绝对路径设置 `LEKIWI_ROOT`（上游仓库）及 `SRTP_LEKIWI_ROOT`（应用副本和运行目录），同一轮安装与启动使用相同值。默认代理沿用当前环境；需要从 WSL 使用宿主机代理时才传自己的 `SRTP_PROXY_PORT`，该变量不写入仓库或全局配置。

## 3. Windows 原生界面（可选）

安装 [Windows Python 3.13 x64](https://www.python.org/downloads/windows/)，确认 PowerShell 的 `py -3.13 --version` 有结果。在 **Windows PowerShell** 进入同一个源码目录：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\setup-desktop.ps1 -SkipLinux
```

这里的执行策略只对新开的 PowerShell 进程有效，不修改系统设置。若已安装第 2 步的系统包但尚未部署 LeKiwi，可去掉 `-SkipLinux`，脚本会先进入 WSL 安装物理依赖。Windows 依赖用 [requirements-desktop.txt](../scripts/requirements-desktop.txt) 安装在此源码目录的 `work/desktop/.venv`。

若 `wsl --list --quiet` 显示 Ubuntu 发行版名称不同，先在 **同一个 PowerShell** 设置 `$env:SRTP_WSL_DISTRO = "你的发行版名"`，再运行安装脚本并用 `& ".\scripts\启动SRTP实验台.cmd"` 启动。默认发行版可以直接双击该脚本。不要使用来自别的电脑的 Windows 快捷方式。Linux 自定义目录若也要传给 Windows 启动的 WSL，给 Windows 会话设置同名环境变量，并通过 [WSLENV](https://learn.microsoft.com/windows/wsl/filesystems#share-environment-variables-between-windows-and-wsl-with-wslenv) 传向 WSL，不要依赖交互式 Bash 的启动文件。

首次在原生端「采集」打开仿真，短点动、保存并到「回看」查看即可。图示见 [当前界面图解](QUICKSTART_ZH.md)；找旧资料请从「训练 → 切换记录…」或「回看 → 切换回看记录…」打开同一记录库。若提示找不到 WSL 运行目录，确认使用同一个 WSL 发行版和 Linux 用户完成第 2 步，并从相同目录启动。在退出项上方的[工作台设置](NATIVE_WORKBENCH_SETTINGS.md)选择渲染方式，保存后下次启动才生效。默认自动选择 Windows 原生渲染；若要明确选择 CPU 软件三维渲染，需要第 2 步同一 WSL 发行版内有可用的 MuJoCo EGL 软件渲染环境，工作台会区分请求和实际后端。渲染方式不决定训练设备。若原生渲染失败，先完成第 2 步的无界面验证再排查 Windows 显卡/OpenGL。不要同时运行原生和 V28。

## 4. 可选完整依赖

在已完成第 2 步的 Ubuntu Bash 中，按实际用途选装。系统脚本安装 FFmpeg 及少数源码依赖需要的编译工具和 Linux 头文件：

```bash
sudo bash scripts/install-lekiwi-system.sh
bash scripts/install-lekiwi-learning.sh --cpu
# 有受支持的 NVIDIA CUDA 驱动并且确实需要 GPU 时，用 --cuda 替代 --cpu。
```

CPU 模式可用命令行 `train --device cpu`；用原生或 V28 的按钮训练前，在启动两者的 **Windows PowerShell** 运行 `$env:SRTP_TRAIN_DEVICE = "cpu"`，再从该窗口启动脚本。未设置时保留原有 CUDA 训练行为；Python 解释器/驱动不符合时不要把它当作基础仿真失败。CPU 模式也安装网页版预览需要的 Rerun；启用 V28 还需要首次下载 npm 的已校验查看器资源。先退出原生端，再运行 [启动SRTP网页版.cmd](../scripts/启动SRTP网页版.cmd)。

初次部署不需要仓库历史里的任何本机日志、代理配置、修复任务、ROS 2 安装或旧模型。实验数据用自己的环境生成或从可信来源导入。公开的[最小复验样本](../evidence/public-research/README.md)单独取用，无需放入个人运行目录。旧证据提供历史口径，不能直接替代自己的验收。
