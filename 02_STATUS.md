# 当前状态

更新日期：2026-11-17（Asia/Hong_Kong）

## 接手摘要

- **当前停点**：统一推物初态与人工试采入口已完成并验证。用户明确“先完成入口，稍后我再采集”，因此没有启动人工试采、训练或策略闭环。
- **首先读取**：`01_PROJECT.md`、本文件、`docs/EVALUATION.md`；实际操作按 `docs/DEVELOPMENT.md` 和 `docs/ENVIRONMENT.md`，历史与失败过程见 `03_HISTORY.md`。本文件同时承担交接，不另设第二份状态真源。
- **代码与数据**：Windows 维护源 `D:/Agent/Chatgpt/SRTP/extension/srtp_lekiwi`；运行脚本 `scripts/run-lekiwi.sh` 同步到 WSL `~/projects/srtp-lekiwi`；上游源码和虚拟环境在 `~/projects/lekiwi`。既有 3 段脚本轨迹为 `~/projects/srtp-lekiwi/runs/scripted-collection/demonstrations.npz`，评价结果为 `evidence/lekiwi/evaluation-20261117/evaluation.json`。
- **已完成与边界**：WSLg 显示、控制、终端键盘输入、物理接触推物、RTX 5060 CUDA、本地 LeRobot 数据及最小行为克隆均有实际证据；3 段脚本轨迹满足暂定平面评价条件，但不是人工专家示范或策略成功率。原版上游 host 未完整通过，已验证的是本项目兼容桥接。
- **恢复建议**：用户准备好后，在 Windows PowerShell 7 交互终端运行 `pwsh -NoProfile -File .\scripts\start-lekiwi-trial.ps1`。入口已复用脚本初态，无需重跑部署和自动回归。实际采集后复核来源并评价本段轨迹；自动 PTY 检查不能标成人工示范。详细操作见 `docs/DEVELOPMENT.md`。
- **操作边界**：优先 CLI/Python，数据与模型只保存在本地；不自动上传或改上游锁文件。主项目已建立 Git，`main` 跟踪私有远端 `kotofa-w/SRTP`；项目目录外的 WSL 数据和模型未包含在备份中。前次有界检查和评价命令均已退出，未安排常驻服务；本次新增的图形入口与 PTY 检查进程均已退出，未检查其他无关进程。

## Git 备份

- 2026-11-17 按用户要求建立本地 `main` 和私有仓库 `https://github.com/kotofa-w/SRTP`。首个提交 `59df21e09436d26ea8c26b671bdd2dc82147e7ae` 已推送并核对远端；后续状态整理随本次提交同步。
- 项目内源代码、说明、小型轨迹和证据纳入 Git；上游源码、虚拟环境、WSL 运行数据集和模型不在仓库内。`.gitattributes` 保证 shell 脚本以 LF 检出。
- 旧文件清理核对：本次没有发现可确认已被替代且符合清理条件的文件，原有成果及失败证据保留。

## 当前阶段

基础环境与最小仿真—控制—数据—GPU 训练闭环已打通；本次完成共享推物初态和可复用人工试采入口。按照用户最新选择，在人工采集前停止；没有新训练或科研算法结果。原版上游 host 的限制仍独立保留。

## 本轮增量：人工试采入口

- `prepare_push_scene` 由脚本和 `teleop --scene push` 共用；控制器首帧同步臂目标，默认试采速度 0.04 m/s。
- `scripts/start-lekiwi-trial.ps1` 为 Windows 交互入口，每次创建唯一 `human-trials/trial-*` 目录，默认 30 秒，可按 Q 提前保存。操作与复核方法见 `docs/DEVELOPMENT.md`。
- NPZ 与 JSON 双文件防覆盖；正常退出和 Ctrl-C 保存已有帧并记录退出原因、输入来源及 `operator_verified=false`。末帧零底盘命令不等于实测速度归零。
- `final-check.json` 实际通过：初态完全一致、首帧目标正确、按键过期/空格停止、记录读回/防覆盖、中断时间戳唯一。受影响的脚本推物回归仍为 0.0655365469 m、3931 手部接触物理步。
- 两秒图形限时检查退出 0；终端 PTY 自动输入的 Q/Ctrl-C 检查各保存 12 帧，时间严格递增、动作非零、末帧零底盘指令，评价可读取。证据位于 `evidence/lekiwi/trial-entry-20261117/`。这些是自动接口测试，未达推物距离要求，不是人工数据或成功率。
- 审查发现中断可能产生重复末帧时间戳，已修正并补充检查；没有等待用户操作的 GUI 或后台采集进程。人工试采与真实任务质量仍未验证。

## 本轮增量：直线推物评价

- `evaluate` CLI 读取现有 NPZ，按 episode 计算世界 +X 进度、横向偏移、采样路径和回退量，报告含数据 SHA-256 并防覆盖。只使用已有 NumPy，不新增依赖。
- 基线协议 `straight-push-world-x-v1`：默认末帧前进至少 5 cm、全程采样横向偏移至多 2 cm。这是明确标注的工程基线，正式研究任务与标准待确认；不推断精确到点、物理接触或策略成功。
- 已有脚本数据 3 段/702 帧评价完成，前进 6.5516/8.5934/10.7031 cm，最大横向偏移 0.1618/0.2317/0.1513 mm，三段均满足平面条件。报告：`evidence/lekiwi/evaluation-20261117/evaluation.json`。接触验证字段为 null；原有逐物理步证据仍保留。
- 最小回归检查通过：直线、横向偏离后返回、回退、时间戳、非有限值、维度、交错 episode、防覆盖。入口 `scripts/check-lekiwi-evaluation.py`；协议与命令见 `docs/EVALUATION.md`。
- 普通沙箱内 WSL 调用报 E_ACCESSDENIED；通过授权执行边界调用现有 WSL Python 后运行成功。WSL 仍提示 localhost 代理未映射，本轮离线评估未使用网络，无需修改代理或系统配置。

## 本阶段实际验收

- 上游 `Ekumen-OS/lekiwi` 提交 `32cf6a69eb320cc22620cdaa529e35f20fc12b1f`，跟踪文件未改。原生 Python 3.12.3、uv 0.13.8、MuJoCo 3.3.6、NumPy 2.3.3、LeRobot 0.4.0、PyTorch 2.7.1+cu128、torchvision 0.22.1+cu128；精确版本见 `evidence/lekiwi/environment.json` 和 `requirements-native.txt`。
- WSLg 图形窗口实际显示 LeKiwi 与单方块；`push --show` 以 CLI 启动图形物理推物并正常结束。程序控制的前进/横移约 0.0961/0.0953 m、旋转约 0.681 rad、肩关节约 24.936°；`control-check.json`。
- 遥操作默认从交互终端读取键盘，复用上游 ArmTeleop，避免依赖鼠标和窗口内置快捷键。终端输入测试捕获 w/a/z/g 等按键，轨迹记录到底盘非零动作、肩关节约 6° 和底盘约 1.02 cm 位移；`keyboard.json`。这些是接口输入测试，不是人工专家示范。
- 真实手部接触推物：物体水平位移约 0.06554 m，夹爪接触 3931 个物理步，无初始机器人重叠、无非手部机器人接触、无外力或运行中改写物体位置；`pushing.json`。
- 采集 3 段不同底盘速度的脚本推物轨迹，共 702 帧。记录底盘、关节、物体位置/四元数、动作及仿真时间；本地 LeRobot v3 state-only 数据集创建、finalize、重载逐项核对通过，无上传；`collection.json`、`dataset.json`。
- RTX 5060 上 CUDA 矩阵计算通过，200 步小型 MLP BC 训练/推理/保存/重载通过；按 episode 分训练 468 帧、验证 234 帧，重载输出最大误差 0。该结果仅证明链路，不是策略泛化或科研效果；`training_metrics.json`。
- 官方 LeKiwiClient 经 SRTP 的 localhost ZMQ 桥接读取状态、控制和超时停轮通过：1 ms 物理步长，15555/15556 端口，底盘实测峰值约 0.02676 m/s、肩约 10.015°，停发后底盘速度接近 0；`bridge-smoke.json`、`bridge-run/bridge-host.json`。桥接为 state-only，不伪造相机图像。
- ROS 2 Jazzy 发布／订阅本轮复验通过；`ros-communication.log`、`ros-talker.log`、`ros-listener.log`。原有 ROS 和系统 Python 保留。
- CLI/Python/MCP/Skill 社区检索已完成，官方 MuJoCo Skills 为首选资料，通用 MuJoCo MCP 仅作为未安装、未实测候选；具体结论见 `docs/AUTOMATION_INTERFACES.md`。不以搜索到项目等同本机可用。

上述相对证据路径均位于 `evidence/lekiwi/`。上游源码/环境在 `~/projects/lekiwi`，扩展运行与数据/模型在 `~/projects/srtp-lekiwi`，维护源在本项目 `extension/`。入口见 `docs/ENVIRONMENT.md`、`docs/DEVELOPMENT.md`。

## 既有环境基线

- 文件库初始化完成；目标、状态、历史、索引与规则入口已建立。
- 沿用现有 Ubuntu-24.04（实际版本 24.04.5 LTS），默认用户 kotofa；存储位于 `D:/Agent/Chatgpt/工作空间迁移/work/archive-route/wsl/Ubuntu`。
- 现有发行版已于 11 月 14 日完成 WSL2 转换，随后实际检查内核为 `6.18.54.1-microsoft-standard-WSL2`，PID 1 为 systemd。
- WSLg 目录存在，`DISPLAY=:0`、`WAYLAND_DISPLAY=wayland-0`。WSL 内 nvidia-smi 识别 RTX 5060 Laptop GPU，显存 8151 MiB、驱动 617.14；这是显示环境与 GPU 可见性检查，不是应用渲染或 CUDA 计算验收。
- 安装 ros-jazzy-desktop、ros-dev-tools、简体中文语言包和 Noto CJK 字体。ROS 位于 `/opt/ros/jazzy`，随现有 Ubuntu 存在 D 盘。
- 用户 Bash 自动加载 ROS；11 月 12 日真实 C++ talker 与 Python listener 通信通过，原记录见 `evidence/ros2-install/`；11 月 16 日迁移后复验见上方本阶段记录。
- 11 月 12 日安装期间的 WSL1 systemd 文件锁错误已修复，当时 dpkg 审计无待配置包；临时兼容库已删除，修复源码及日志保留。
- WSL2 迁移后 SageMath 10.9 的启动与一次因式分解已通过，原归档数据库与 Sage 启动文件的校验值保持一致。该验证属于共享环境迁移，不代表 SRTP 仿真已运行。

## 未完成与限制

- MuJoCo 图形与物理已验证；RViz/rqt 图形窗口、Gazebo、真实机器人和跨设备网络仍未验证。没有安装完整 Ubuntu 桌面，中文支持不代表 ROS 工具完整汉化。
- 原版上游 host 每帧仅推进一个 1 ms 物理步，官方客户端的臂部响应未达到预定验收门槛；放大到 10 ms 的配置复验发生数值发散，已拒绝作为有效结果。原始日志和失败记录在 `upstream-client-*`；当前使用保持 1 ms 步长的 SRTP 兼容桥接，不继续重复这两条失败路线。
- 当前示范是脚本轨迹及 CLI 输入链路测试；没有人工专家示范、图像策略、完整连续推物算法、Flow Matching、ACT 训练、策略闭环成功率或泛化评测结果。
- DNS 和直接 HTTPS 已在 WSL2 中通过检查；Windows localhost 代理未自动映射。通过当前默认网关显式访问代理已测试成功，但未设置持久代理，网关地址可能变化。
- 环境部署范围已由用户明确；后续研究任务、团队分工和评测协议仍需确认。主项目已上传到私有 GitHub 仓库；WSL 运行数据集和模型未上传，项目内小型验收轨迹包含在仓库中。Docker 未安装，本阶段未发现必须使用容器的阻塞。

## 进程与恢复

此前安装、图形演示、训练、ROS 测试及桥接验收进程已结束；本轮自动回归、限时图形入口及 PTY 检查均退出 0，没有安排保活、常驻服务器或等待操作的 GUI。恢复首个动作：用户准备好后运行 `scripts/start-lekiwi-trial.ps1` 进行人工试采；不重跑部署和已通过检查。日常运行入口：`scripts/run-lekiwi.sh`。`scripts/repair-wsl1.sh` 仅为此前故障的审查材料，不用于当前环境。

## 下一步

用户已选择稍后自行试采。入口完成后在此停止，下一步对实际人工轨迹核对来源与离线指标，再确认闭环评测初态与任务，后续开展连续推物控制与学习。转弯任务、接触连续性与策略泛化尚未实现；不是自动执行队列。

## 清理核对

已清理本次 skills.sh 检索的临时 npm 缓存。原上游 host 失败日志、早期姿态探针与既有 WSL1 修复记录是必要证据，保留并与正式通过结果区分；没有仅凭日期删除旧记录或当前成果。

11 月 17 日增量后复核：没有可确认已被替代的独立旧文件，原证据和脚本均保留。本轮回归检查临时数据由 TemporaryDirectory 自动清理，未修改或覆盖已有示范/模型。
