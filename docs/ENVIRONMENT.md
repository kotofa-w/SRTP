# LeKiwi 本机环境与运行

本项目在 Windows 11 的 WSL2 Ubuntu 24.04 中运行 MuJoCo，通过 WSLg 显示窗口。当前扩展直接驱动物理模型；这些命令不经过 ROS 2，也不证明 ROS 2 桥接已完成。当前状态以项目 `02_STATUS.md` 为准。

## 路径与版本

| 内容 | 位置或版本 |
| --- | --- |
| Windows 项目源 | `D:\Agent\Chatgpt\SRTP` |
| SRTP 扩展源 | `D:\Agent\Chatgpt\SRTP\extension` |
| WSL 上游仓库与环境 | `~/projects/lekiwi`、其中的 `.venv` |
| WSL 扩展运行副本 | `~/projects/srtp-lekiwi` |
| Python / uv | 3.12.3 / 0.13.8 |
| LeKiwi 上游提交 | `32cf6a69eb320cc22620cdaa529e35f20fc12b1f` |
| 根锁文件版本 | MuJoCo 3.3.6、NumPy 2.3.3、LeRobot 0.4.0 |
| GPU 已安装 | 官方 cu128 源的 PyTorch 2.7.1+cu128、torchvision 0.22.1，CUDA 12.8，RTX 5060 |
| 系统视频库 | FFmpeg 6.1.1，修复 TorchCodec 缺少 libavdevice.so.60 |

`run-lekiwi.sh` 每次将 Windows 的 `extension` 复制到 WSL 运行目录，使用上游 `.venv/bin/python` 启动。修改应写回 Windows 扩展源；只改 Linux 副本会在下次启动时被替换。`LEKIWI_ROOT`、`SRTP_LEKIWI_ROOT` 可覆盖默认仓库和运行目录。

已实际完成 CUDA 矩阵计算（结果64）、本地 LeRobot 导出逐项重载和200步GPU训练。三集702帧脚本数据按episode划分为468帧训练、234帧验证；训练15.46秒，normalized MSE训练0.03494、验证0.15520，保存重载输出误差0。这些结果证明流程运行，不代表策略任务成功率或泛化能力。

## 已有运行证据

WSLg 窗口已目视确认显示上游机器人和单方块。真实控制检查得到：前进约 0.0961m、横移约 0.0953m、旋转约 0.681rad、肩关节约 24.936°。

推物证据位于 `work/push_verified_01`：方块水平位移 0.06553655m，Moving_Jaw 接触 3931 个物理步，初始化时机器人与方块无接触，过程中无底盘等非手部接触。该脚本数据仅用于流程演示。

## 从 Windows CMD 启动

以下命令可直接粘贴到 CMD。运行目录需选新名称；推物、训练等产物存在时会拒绝覆盖。

```bat
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh check --output /home/kotofa/projects/srtp-lekiwi/runs/check-01
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh viewer
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh teleop --input terminal --record /home/kotofa/projects/srtp-lekiwi/runs/manual-01.npz
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh push --output /home/kotofa/projects/srtp-lekiwi/runs/push-01
```

默认在交互终端中输入，焦点留在启动命令的终端，避免与viewer内置快捷键冲突。`WASD` 平移，`Z/X` 旋转；`G/T` 肩部水平，`Y/H` 肩部升降，`U/J` 肘部，`I/K` 腕部屈伸，`O/L` 腕部旋转，`P/;` 夹爪；`R/F` 调底盘速度，空格清除当前方向命令，`Q` 退出。可选 `--input window` 才切换到窗口回调输入；该模式还支持 Esc退出。

方向命令 0.2 秒未收到重复事件即归零；机械臂停止继续增量后保持目标角度。持续按键依赖系统按键重复；这不是按键释放事件驱动的遥操。终端模式需要TTY，管道输入会明确报错。关闭窗口也能退出，`--seconds 10` 可限定窗口运行时间，默认 `0` 持续运行至关闭。已通过终端接口注入按键验证；该测试不是人类专家示范。

## 在 Ubuntu 终端运行

```bash
bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh viewer --seconds 10
bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh push --output "$HOME/projects/srtp-lekiwi/runs/push-02"
bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh push --show --output "$HOME/projects/srtp-lekiwi/runs/push-view-01"
```

默认 `--output` 为 `~/projects/srtp-lekiwi/runs`。`check` 写控制指标；`teleop --record` 保存 NPZ 与来源说明，并在输出目录写 `keyboard-events.json`。采集仅在窗口正常退出后保存，录制期间不要强制结束进程。

## 安装复现与代理

基础安装和学习依赖安装分开执行，避免基础图形检查依赖大体积 GPU 下载。

```bat
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/setup-lekiwi.sh
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/install-lekiwi-learning.sh
wsl.exe -d Ubuntu-24.04 -u root --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/install-lekiwi-system.sh
```

基础脚本克隆上游、创建 Python 3.12 环境，按根锁文件安装物理层；`LEKIWI_REF`默认固定上述提交，已有checkout不匹配会拒绝覆盖。学习脚本从官方 cu128 源选择固定 torch/torchvision 版本，再导出根工作区依赖；保留 cu128 轮子匹配的 NVIDIA 运行库，最后执行依赖检查和 CUDA 矩阵计算。

需要 Windows 现有代理时，仅对安装进程传 `SRTP_PROXY_PORT`。当前发现的端口是 65532，环境变化后先核对；脚本自动读取 WSL 默认网关，不改系统或 shell 全局代理。

```bat
wsl.exe -d Ubuntu-24.04 --exec env SRTP_PROXY_PORT=65532 bash /mnt/d/Agent/Chatgpt/SRTP/scripts/install-lekiwi-learning.sh
```

上游 `lekiwi_sim_host` → 官方 `LeKiwiClient` 已真实连接、读观测并得到约0.02996m/s底盘响应；默认1ms步长下短时肩部响应未达到探针2°阈值，完整控制验收仍为部分完成。10ms步长复验出现数值发散，已拒绝该配置；不据此声称通过。见 `evidence/lekiwi/upstream-client-smoke-02.json`、`-03.json`及对应host日志。测试host均已关闭、端口清空。上游键盘客户端本身尚未单独验收。

本地适配bridge已通过官方客户端真实验收：肩变化10.01509°、底盘峰值0.026763m/s、watchdog停发后速度约6.91e-9m/s且保持臂姿态。它保持1ms物理步，每帧批量步进，默认127.0.0.1:15555/15556，仅传状态。可在Ubuntu终端有限时启动：

```bash
bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh host --cmd-port 15555 --obs-port 15556 --seconds 30 --output "$HOME/projects/srtp-lekiwi/runs/bridge-01"
```

官方客户端须设置`cameras={}`，端口字段为`port_zmq_cmd`、`port_zmq_observations`；不要连接真实硬件地址。桥接证据见`evidence/lekiwi/bridge-smoke.json`，本次测试进程与端口均已清理。

上游嵌套 `packages/lekiwi_teleoperate/uv.lock` 仍锁 LeRobot 0.3.3；本工程使用仓库根锁的0.4.0。程序与Skill选型见 [AUTOMATION_INTERFACES.md](AUTOMATION_INTERFACES.md)。
