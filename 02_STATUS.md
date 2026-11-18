# 当前状态

更新日期：2026-11-18（Asia/Hong_Kong）

## 接手摘要

- **当前停点**：MuJoCo 3.3.6 汉化计划的五个阶段已完成，八章均已交付。入口为 [中文概述](docs/mujoco_zh/00_OVERVIEW.md)。MJCF 中文属性参考覆盖实际接受的 1,446 个路径–属性组合，另注明两个被同版读取器拒绝的文档条目。
- **首先读取**：`HANDOVER.md`、`01_PROJECT.md`、本文件、`docs/MUJOCO_3_COMPLEMENTARY_ZH.md`；实际操作按 `docs/DEVELOPMENT.md`，历史见 `03_HISTORY.md`。
- **交付技能包**：目录位于 `D:/Agent/Chatgpt/SRTP/codex-robotics-skills/`，归档为 `codex-robotics-skills.zip`。`mujoco-studio-web` 1.0.1 修复 Windows 启动和示例中文显示。MuJoCo 4.0.1 下实测 PowerShell 启动、Chrome 3D 渲染、中文标签、Seed 调节、Control API 和 Hot-Reload。现有 LeKiwi 试采继续使用 WSLg，WebViewer 尚未接入 LeKiwi 场景。
- **项目级技能**：`mujoco-studio-web` 已升级为 1.0.3，部署目录 `.agents/skills/mujoco-studio-web` 的 17 个文件与压缩包一致。示例面板的 **English only** 和 **Show Chinese** 可即时开关中文，MuJoCo 4.0.1 浏览器实测双向切换且保留 Seed 和仿真进度。默认 Chrome 自动打开和 Codex 自动发现未确认。测试环境与服务已清理。
- **代码与数据**：Windows 维护源 `D:/Agent/Chatgpt/SRTP/extension/srtp_lekiwi`；运行脚本 `scripts/run-lekiwi.sh` 同步到 WSL `~/projects/srtp-lekiwi`；上游源码和虚拟环境在 `~/projects/lekiwi`。既有 3 段脚本轨迹为 `~/projects/srtp-lekiwi/runs/scripted-collection/demonstrations.npz`，评价结果为 `evidence/lekiwi/evaluation-20261117/evaluation.json`。
- **已完成与边界**：WSLg 显示、控制、终端键盘输入、物理接触推物、RTX 5060 CUDA、本地 LeRobot 数据及最小行为克隆均有实际证据；3 段脚本轨迹满足暂定平面评价条件，但不是人工专家示范或策略成功率。原版上游 host 未完整通过，已验证的是本项目兼容桥接。
- **恢复建议**：用户准备好后，在 Windows PowerShell 7 交互终端运行 `pwsh -NoProfile -File .\scripts\start-lekiwi-trial.ps1` 进行 LeKiwi 试采；Codex 技能包按 `codex-robotics-skills/README.md` 说明直接复制到 `~/.codex/skills/` 即可。详细操作见 `docs/DEVELOPMENT.md`。
- **操作边界**：优先 CLI/Python，数据与模型只保存在本地；不自动上传或改上游锁文件。主项目已建立 Git，`main` 跟踪私有远端 `kotofa-w/SRTP`；项目目录外的 WSL 数据和模型未包含在备份中。前次有界检查和评价命令均已退出，未安排常驻服务；本次新增的技能包与压缩包均已生成并索引。

## 汉化交付验收

- 阶段 1：概述和建模已完成，五个独立示例按既有记录通过。
- 阶段 2：XML 字典完成 169 条 schema 路径的导航及其属性中文释义，复用字段通过通用表和交叉引用查阅。另补 schema 表外的 include、frame 和 replicate。用 3.3.6 最小模型验证肌腱长度、执行器范围继承、传感器数据布局和可变形体。已通过的资产与接触检查见历史。
- 阶段 3：Python 原生绑定与 MjSpec 两章的 11 个无界面代码块在 WSL MuJoCo 3.3.6 实跑通过。原样运行 10 秒 Passive Viewer 示例，窗口启动、步进、同步及自动退出通过，推进约 7.268 仿真秒。键鼠、离屏渲染和 USD 未单独验证。
- 阶段 4：计算章节覆盖动力学、执行器与被动力、积分、约束推导、两类摩擦锥、碰撞管线与导数。两种摩擦锥分别生成 3、4 行约束，运动方程残差均为 0。流体小节保留惯性盒公式与椭球模型参数。
- 阶段 5：C API 最小程序与动态传感器插件、内存资源提供器示例通过 GCC 编译与运行，传感器返回 42。线缆和启用拉伸弹性的二维布料各推进 100 步且无警告。布料相同位移下启用/禁用拉伸的被动力向量差范数约 0.05804。
- 交付为交接中列出的八章同版本中文译编，长案例、配图和部分推导通过官方链接查阅。局部运行检查的边界见各章。八章文档、交接和配套技能包纳入本次私有仓库备份提交。检查进程已退出。

## 汉化阶段 1 验收

- 固定官方 3.3.6 源文与链接，保留 API、数组名与 MJCF 标识符，公式采用 LaTeX。本地附上游 Apache 2.0 许可。Read the Docs 直接下载返回 HTTP 403，改用官方仓库 3.3.6 标签源码对照。
- WSL 现有 MuJoCo 3.3.6 实跑两章全部 5 个独立示例。检查方块 10 秒终态、平面平台自由度与默认颜色、回差关节和球的回弹，并复测先行增补的线缆 XML 和 `MjSpec` 挂载。同步勘误分步积分行为、关节状态地址、Python 内存资源入口和约束属性。普通沙箱调用 WSL 被拒后，经提升边界用已有环境通过，所有检查均已退出。
- WebViewer 1.0.2 的维护源、项目安装目录和压缩包中 17 个文件逐一一致。项目范围内只找到两份包内 `viewer_plugin.py`，没有另一个已生成的工作区插件可合并。

## 本轮增量：接手文件与 Codex 提示词聚焦汉化专项

- **剔除无关任务，专项聚焦汉化**：按用户明确指示“只做汉化任务”，完全重构 [HANDOVER.md](HANDOVER.md)。剔除移动底盘推物、数据集采集和行为克隆策略等复杂科研任务，将目标收拢为纯粹的 **MuJoCo 3.3.6 官方文档系统性汉化工程**。
- **汉化架构与目录规范落地**：明确输出目录为 `docs/mujoco_zh/`，规划了 8 大分模块结构（00_OVERVIEW、01_MODELING、02_XML_REFERENCE、03_PYTHON_API、04_MJSPEC_GUIDE、05_COMPUTATION、06_PROGRAMMING_C、07_PLUGINS）。
- **术语保留准则**：严格确立严禁机械直译的核心原则（`MuJoCo`, `MjModel`, `MjData`, `MjSpec`, `qpos`, `qvel`, `ctrl`, `implicitfast`, `solref` 等核心标识符必须保留英文）。
- **纯粹的 Codex 汉化开箱提示词**：重构并输出仅包含文档汉化执行链路的完整提示词，涵盖 5 个递进阶段，引导 Codex 从 `docs/mujoco_zh/00_OVERVIEW.md` 和 `01_MODELING.md` 开始推进。

## 本轮增量：MuJoCo 3.3.6 缺失核心文档自主翻译与补全

- **版本与缺口核对**：实测 WSL 环境基线为 `MuJoCo 3.3.6`。国内社区既有翻译（`docs.mujoco.cn` 等）主要覆盖基础 Overview 与早期 XML 概念，但对 3.x 关键革新（官方 Python 原生绑定设计、3.2+ 核心特性 `MjSpec` 程序化动态建模、`implicitfast` 快速隐式积分器与 `<plugin>` 扩展机制）存在全面断档。
- **自主翻译与补齐交付**：编写并落地本地中文技术参考文档 [MUJOCO_3_COMPLEMENTARY_ZH.md](docs/MUJOCO_3_COMPLEMENTARY_ZH.md)，系统补充：
  1. **原生 Python 绑定完全指南**：`MjModel`（只读静态物理描述）与 `MjData`（动态状态/缓存）生命周期契约、命名空间（Named Access）与直接切片、`mj_step1`/`mj_step2`/`mj_forward` 分步推进范式、`mujoco.viewer.launch_passive` 非阻塞多线程查看器。
  2. **`MjSpec` 程序化动态建模手册**：解耦 XML 解析与编译的 3.x 机制、对象树动态增删（`worldbody.add_body`、`add_geom`、`add_joint`）、`attach_body` 组合装配与命名空间隔离、重新编译安全生命周期。
  3. **3.x 求解器与 XML 新特性**：`implicitfast` 数值积分与刚性接触稳定性调优、`<plugin>` 动态链接机制、`solref`/`solimp` 接触穿透与平滑过渡参数调优原则。
- **索引同步**：已同步记录至 `04_FILE_INDEX.md`，当前总文件数更新为 119。

## 本轮增量：Codex 机器人技能包与替代方案落地

- 替代方案落地：将原版依赖 Antigravity 专有 `sidecar://` 边栏的 3D 仿真机制重构为通用的 `mujoco-studio-web` 技能。底层启动 `studiod` 守护进程，支持自动唤起系统浏览器访问 `http://127.0.0.1:<port>` 进行实时 3D 物理渲染、Dear ImGui 交互调参及毫秒级热重载 (Hot-Reload)。
- 界面中文语言包与术语保留：
  - 编写 `studiod/i18n.py` 语言包与术语对照模块；
  - 交互面板模板 `viewer_plugin.py` 采用中英双语与中文 Tooltip 提示，兼顾字体兼容性与操作直观性；
  - 控制台与启动脚本输出优雅的中文状态横幅，提供 WebViewer 与 Control API 直达链接；
  - 完整保留 `MuJoCo`, `Simulation`, `qpos`, `qvel`, `Actuator`, `Hot-Reload`, `MjModel`, `MjData`, `Bake` 等专业学术与开源核心术语。
- 完整打包核心机器人技能：包含 `mujoco-studio-web`、`mujoco-studio`、`mujoco-python`、`iteration` (Done means measured 阶段度量)、`mujoco-rendering` (离屏渲染) 及 `motion-planning` (碰撞规避规划)。
- 配套交付物：
  - `README.md`：提供 Windows PowerShell 与 Linux/WSL/macOS 的一键复制命令及完整使用说明；
  - `AGENTS_SNIPPET.md`：提供可直接追加到 Codex `AGENTS.md` 的规范规则；
  - 提供完整解压目录 `codex-robotics-skills/` 及单文件归档 `codex-robotics-skills.zip`。


## Git 备份

- 2026-11-17 按用户要求建立本地 `main` 和私有仓库 `https://github.com/kotofa-w/SRTP`。首个提交 `59df21e09436d26ea8c26b671bdd2dc82147e7ae` 已推送并核对远端；后续状态整理随本次提交同步。
- 项目内源代码、说明、小型轨迹和证据纳入 Git；上游源码、虚拟环境、WSL 运行数据集和模型不在仓库内。`.gitattributes` 保证 shell 脚本以 LF 检出。
- 旧文件清理核对：本次没有发现可确认已被替代且符合清理条件的文件，原有成果及失败证据保留。

## LeKiwi 既有阶段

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

汉化计划内无剩余阶段。维护时以 MuJoCo 3.3.6 标签为真源，从 [中文概述](docs/mujoco_zh/00_OVERVIEW.md) 进入各章，按具体问题补译、勘误或增加验证。LeKiwi 人工试采等待用户另行安排。

## 清理核对

已清理本次 skills.sh 检索的临时 npm 缓存。原上游 host 失败日志、早期姿态探针与既有 WSL1 修复记录是必要证据，保留并与正式通过结果区分；没有仅凭日期删除旧记录或当前成果。

11 月 17 日增量后复核：没有可确认已被替代的独立旧文件，原证据和脚本均保留。本轮回归检查临时数据由 TemporaryDirectory 自动清理，未修改或覆盖已有示范/模型。
