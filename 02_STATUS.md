# 当前状态

更新日期：2026-12-03（Asia/Hong_Kong）

## 2026-12-03 挂机断点

- **实验台版本 12**。Windows 网页查看器固定为 Rerun 0.39.0，WSL 服务和 SDK 仍为 0.26.2。实时预览关启动更新检查，配置查看器内存限额 600 MB，服务端历史仍为 16 MB。右杆构图与旧版接近，正式版 Edge＋WSL 模拟 Xbox 回归通过，录制 429／104 帧，来源正确。正常审核入口也打开了原 0.26.2 RRD 文件，正常显示俯视、关节曲线与 2.933 秒时间轴，无外网请求。6 分钟隔离测试中 Edge 私有内存 706→747 MiB，WASM 线性内存峰值 104 MiB。历史组也有缓存和画幅差异，未触发限额回收，随后最终构图通过近八分钟真实录制及刷新重连。[版本 12 验收](evidence/lekiwi/rerun-webviewer-v12-20261203.json)

- **全量状态减少重复扫描**。39 条实验记录和 35 条轨迹时，同一份数据的读取中位由 1518 毫秒降到缓存命中的 3.1 毫秒。按页面 2 秒轮询的 11 次样本中，9 次快速读取，2 次冷重读仍约 1.5–1.6 秒。本台保存立即失效，窗口外的手工新增或删除由最长 10 秒的服务端缓存过期后重新发现。连接中断时 GET 不再尝试二次写 503。[状态取样](evidence/lekiwi/experiment-desk-state-cache-20261203.json)
- **版本 12 持续录制**。最终配置实机一次录制 7 分 50 秒（仿真时间 491.567 秒），保存和回读 14,748 帧。早晚 6 次底盘和肩部实测动作，46 个窗口无意外撤控，最大预览落后 2 步，最差窗口 P95 79.9 毫秒，超过 150 毫秒的间隔 0 次。Edge 私有内存 706→790 MiB。同仿真刷新后再次手动取控成功。此轮为间歇输入，未达到 600 MB 查看器回收阈值，真人持续操作待测。[最终版持续录制](evidence/lekiwi/rerun-webviewer-v12-20261203.json)
- **版本 11 实时采集已复核**。在原生 HTTP 页面注入持续递增的显示帧延迟，底盘有真实运动时，发布帧 116、页面已见帧 78.5，实验台撤控且将底盘指令归零。画面追上后保持撤控，手动取控后真实运动恢复。旧时序淘汰后刷新同一仿真，右杆设置的偏航 16°、俯仰 5.55°、枢轴及蓝灰背景保留，刷新前后非背景像素 99.845% 一致。刷新后 6.04 秒再次手动取得控制并驱动底盘。[原生页面验收](evidence/lekiwi/live-preview-control-20261203.json)

- **刷新后快速重连**。Rerun 0.26.2 先发送服务端预览历史。前台 Edge＋WSL 各静置 120 秒后刷新同一仿真，历史缓存 64→16 MB 使可手动取控的时间由 22.02→5.40 秒。前 5 秒发布帧到查看器本地最新帧的落后中位数 3204→268 步。16 MB 已用于本地代码。复验中一次默认画面读到后停在 206 帧，仿真仍到 1572 帧，取控正确禁用。非默认视角重连已在版本 11 原生页面复核。连续长时间操控与内存仍有待验证。[对照与失败边界](evidence/lekiwi/live-preview-reconnect-20261203.json)
- **移动录制**。最新 Edge＋WSL 模拟 Xbox 全链回归通过，纯手柄 397 帧、混合 109 帧，LB 同任务切键盘、Q/Z、ArrowUp、8 个升降、视角及断连停轮验证通过。早期合成 iframe 的 30 帧测试遇到 Edge 本机地址访问限制，原生页面验收已覆盖同一门禁。实体设备待测。[输入证据](evidence/lekiwi/live-preview-reconnect-20261203.json)

- **实时预览降负载**。采用 MuJoCo 刚性组与 Rerun 父子变换，42 个几何体共用 11 个动态位姿。两组各约 6 分钟的本机 Edge＋WSL 对照中，预览间隔超过 150 ms 的次数由 228 降到 16，最差窗口 P95 从 534.3 ms 降到 128.1 ms，最多落后由 448 降到 40 个仿真步。物理和录制仍按原 30 Hz 配置。[两组原始数据](evidence/lekiwi/live-preview-performance-20261203.json)
- **输入与启动**。松开 LB 时立即采样，避免吞掉新按键。画面落后超过 30 步时撤控并提示追赶，Node 隔离及前台 Edge 实机检查通过。WSL 内部独占创建会话日志，已随新版完成实际启动。Xbox 实体设备仍待实测。
- **原回合与训练归属可追溯**。结果表显示选集来源与实际训练或验证归属。原 226 帧选集完成 RTX 5060 的 200 步训练，68 帧验证、158 帧训练，模型重载误差 0，重开浏览器可访问模型和报告。两段均未达到暂定推物条件。14 个源与原导出文件哈希一致，新增评价和训练结果已挂回原选集。[验收](evidence/lekiwi/experiment-desk-training-20261203.json)
- **Rerun 0.39.0 隔离验证**。可接收 0.26.2 实时流并打开既有 RRD。实时窗口新增坐标轴箭头遮挡机器人，尚不适合直接替换。已传入内存限额，实际长时回收待测。随后已隔离修正坐标轴和构图并通过版本 12 正式预览短测。[验证记录与截图](work/experiment-desk-runtime/overnight-tools/rerun-0.39.0-smoke-summary.md)
- **续跑断点**。原聊天于香港时间 09:47 已自动恢复。当前 5 小时额度剩 21%，周额度剩 28%。下一轮回收压力验证及异常诊断需要完整预算，已安排原聊天于 14:50 续跑，5 小时额度预计 14:47 自然恢复。正式版本 12 的完整运行产物保留在本地，无测试台、Edge 或临时 WSL 运行目录，暂停时撤销保活。恢复先用隔离小限额验证 Rerun 内存回收后视图与轨迹控制，已有训练、回看和录制不重复。

## 接手摘要

- **本轮备份范围**。私有 `main` 的上一基线为 `46acb4e`。本次快照纳入 V12 源码、验证脚本、接手说明与六份小型验收 JSON。WSL 轨迹、数据集、模型和本机缓存由原机保存。[接手入口](HANDOVER.md#从这里接手)
- **待验证与排查**。实体 Xbox One 的 USB／蓝牙输入和真人试采待测。较长的手柄与键盘组合回归曾在 Q/Z 联按及随后的 ArrowUp 输入处未通过。纯键盘和从手柄切回键盘的定向复测均通过。另有一次 Edge 等待预览超时，重连同一会话后恢复。接手先记录报错时的浏览器提示、请求确认和 WSL 控制状态，再定位偶发失效。[问题记录](03_HISTORY.md#2026-12-02--机械臂升降与取控滚动校正) · [定向验收](evidence/lekiwi/vertical-controls-20261202.json)
- **网页升降键和取控滚动已校正**。以 MuJoCo 下游关节的实际高度判定方向，肩、肘、腕在推物初态的正角度均对应下降，已反向映射网页升降键及相同手柄动作。Edge 实测八个键输入，取控期间方向键、滚轮和中键保持页面在 70 px，Esc 后滚动恢复，并正常保存。[验收](evidence/lekiwi/vertical-controls-20261202.json)

- **Xbox 十字键与视角调整已验证**。十字键左右控制底盘转向和机械臂腕旋转，Y/A 升降肘部。右杆独立环绕底盘与方块的初始中点，松开 LB 仍可观察。Edge 模拟标准 Xbox 输入，实测 WSL 底盘、机械臂和画面上下方向，并验证转动视角不触发机器人动作。[验收](evidence/lekiwi/gamepad-camera-20261202.json)

- **网页键位和 Xbox One 手柄支持已实现**。键盘增加 Q/E 和方向键肩部控制，兼容原有 LeKiwi 键位。Edge 注入标准手柄输入，实际驱动 WSL 的底盘和机械臂并验证归中、断开、失焦和来源记录。采集区可查看两套游戏式键位图，打开图例会停轮。实体手柄的连接与手感待实测。[当前操作说明](docs/DEVELOPMENT.md#xbox-one-手柄) · [首版验收](evidence/lekiwi/gamepad-controls-20261202.json)

- **实验台界面改进第一阶段已通过有头 Edge 与真实 WSL 验收**。主操作在固定位置切换，红色停轮按钮独立。最新回执可标记、排除重录、查看本次全部回合，或直接结束采集并回看。三种视口共检查 15 个状态画面。同一实例录制 68、89、158 帧，第二和第三段复位初态一致。注入保存及关闭失败时未启动回看，重试后仍打开原选的第二段，排除轨迹哈希一致。松键、失焦、独立停轮、断线和画面冻结保护通过，断线后 266.9 ms 撤销指令。测试样本未人工复核。[方案](docs/EXPERIMENT_DESK_UI_PLAN.md) · [验收](evidence/lekiwi/experiment-desk-ui-20261202/acceptance.json)
- **实验台界面改进第二阶段已通过验收**。三个同页入口支持键盘定位和浏览器后退，手动会话选择与当前实验记录在轮询中保持。审核显示待审、保留和排除数量，支持全部保留与自定义选集。真实选集 `20261202-152634-ca34b7c1` 按原顺序导出第 1、3 段共 226 帧，LeRobot 回读 5 项字段一致，三条原轨迹哈希未变。训练、结果入口已验证可达，沿用已有 GPU 训练证据。[第二阶段验收](evidence/lekiwi/experiment-desk-review-ui-20261202/acceptance.json)
- **实验与科研边界**。新选集 `20261202-152634-ca34b7c1` 的训练、真人试采手感和示范质量仍待验证。最近完成的独立验收实例均已退出。[开发说明](docs/DEVELOPMENT.md#srtp-实验台)

- **人工采集改进三阶段均已实现并通过自动化验收**。单窗可一次开录并取控，保存后可一键复位续录、排除重录或从当前位置续录。保存回执显示时长、帧数和按键次数，可以直接审核并定位回看。同一实例实录三段，复位后的两段初态一致，排除轨迹哈希未变，第 1、3 段按顺序导出并回读 146 帧。断连后 252.28 ms 撤销底盘指令。自动样本均标为未人工复核。[验收](evidence/lekiwi/collection-workflow-20261202/acceptance.json)
- **人工采集改进第一阶段已完成自动化验收**。修复在途心跳吞短按，以及 Windows 端口转发尚未就绪时偶发卡在「等待画面」的问题。前台 Edge 短按测试中，底盘、机械臂各 30 次均生效。Rerun 保留默认微批配置，按键到画面时间轴的 P95 分别为 122.9 ms 和 113.4 ms，另有四次实际画面抽测为 77–116 ms。断连后 254.8 ms 撤销底盘指令，三段自动保存与回读通过。操作者手感和人工示范质量待真人试采。[方案](docs/COLLECTION_IMPROVEMENTS.md) · [验收](evidence/lekiwi/collection-latency-20261202/README.md)

- **回看、审核与批量导出已验收**：使用上一阶段 3 段验收轨迹，在网页回看状态时间轴、标记保留和排除，按选中顺序导出第 1、3 段。合并共 75 帧，5 项字段经 LeRobot 实际回读；排除的原文件仍在。选集记录 `20261126-014834-1c65df52` 可接已有 GPU 训练。 [审核验收](evidence/lekiwi/experiment-desk-review-20261126/acceptance.json) · [回看界面](evidence/lekiwi/experiment-desk-review-20261126/state-replay.png)
- **审核选集一键评价与训练已验收**：选集 `20261126-014834-1c65df52` 复用两段 75 帧的现有 LeRobot 导出。RTX 5060 完成 200 步 BC，模型重载误差为 0。浏览器重开后能从原选集访问评价报告、训练报告与模型。两段验收轨迹均未达到暂定推物条件，仅验证工作流。 [训练验收](evidence/lekiwi/experiment-desk-review-20261126/training-acceptance.json)

- **单窗采集改造第一阶段已验收**：双击原 Windows 入口，点击「打开单窗仿真」。同一 WSL MuJoCo 3.3.6 实例负责物理、控制和采集，内嵌 Rerun 0.26.2 显示画面。页面可试操作、录制、停止保存、复位再录，并保留实际保存时刻的分钟和序号。现有独立窗口和离线链路仍可使用。 [开发说明](docs/DEVELOPMENT.md#单窗采集)
- **单窗采集验收**：浏览器自动按键驱动真实 WSL 底盘与机械臂，同一实例录制 3 段并从第三条记录评价。控制约 29.69 Hz，预览发布约 14.84 Hz，浏览器时间轴持续推进。松键、失焦、断线、预览冻结均验证撤销运动指令，断线租约实测 274.64 ms。两本机监听均已释放。人工演示质量待验证。 [验收记录](evidence/lekiwi/experiment-desk-live-20261126/acceptance.json)
- **备份范围**：实验台单窗采集、审核、选集训练及其验收材料纳入项目 `main` 的版本管理。改造前基线为 `b3bc0dc24e471d716341fbcaba03db2178166c63`。WSL 运行数据、模型与本地缓存由本机保存。

- **SRTP 实验台第一阶段已验收**：在 Windows 双击 [启动SRTP实验台.cmd](scripts/启动SRTP实验台.cmd) 打开本地页面。可发起现有 WSLg 键盘试采，选择已有轨迹评价、导出和训练，查看同一记录的状态、报告和模型。入口与操作见 [开发说明](docs/DEVELOPMENT.md#srtp-实验台)。本机端口 `48766`，产物保存在 WSL 的 `~/projects/srtp-lekiwi/runs/experiment-desk/`。
- **实验台使用修订已验收**：新试采按实际保存时间标到分钟，同分钟用序号区分，界面、保存目录和下载名可对应。刷新恢复本浏览器的选择，切回新建恢复默认参数，可明确沿用旧参数。结果页显示逐段评价、下一步和打开产物目录。 [使用验收](evidence/lekiwi/experiment-desk-20261125/usage-acceptance.json)

- **Windows 独立 Studio 汉化**：本机已生成隔离的 4.0.1 汉化 EXE，位于 `work/studio-native-zh/release-4.0.1-zh/`。已有初版窗口中文界面和三维渲染检查，末版 Run/Reload 译文仍待界面复核。桌面 25 号入口指向官方安装版，26、27 号为 WebViewer 入口。

- **Studio 界面汉化当前停点**：正式1.0.5已同步项目安装和正式ZIP，新增可双击的“开启汉化.cmd / 关闭汉化.cmd”；用户已确认采用启动入口方式。原有1.0.4 GUI证据继续有效，8项一键入口参数/环境/退出检查通过；安装54文件、正式包62文件一致。C++内部控件仍英文；使用见 docs/MUJOCO_STUDIO_ZH_PATCH.md。

- **当前停点**：MuJoCo 3.3.6 汉化计划的五个阶段已完成，八章均已交付。入口为 [中文概述](docs/mujoco_zh/00_OVERVIEW.md)。MJCF 中文属性参考覆盖实际接受的 1,446 个路径–属性组合，另注明两个被同版读取器拒绝的文档条目。
- **首先读取**：`HANDOVER.md`、`01_PROJECT.md`、本文件、`docs/MUJOCO_3_COMPLEMENTARY_ZH.md`；实际操作按 `docs/DEVELOPMENT.md`，历史见 `03_HISTORY.md`。
- **交付技能包**：维护源 `codex-robotics-skills/`，正式包 `codex-robotics-skills.zip`。Web 技能含 Windows MuJoCo 4.0.1 的 Python 菜单和侧栏汉化。LeKiwi 实验台使用自己的 Rerun 预览，独立窗口试采仍可通过 WSLg 启动。
- **项目级技能**：已升级1.0.5，`.agents/skills/mujoco-studio-web`与维护源54文件一致，正式ZIP62文件一致。汉化界面及退出恢复复用1.0.4已通过证据；新双击入口及失败环境恢复8项检查通过。无运行测试服务。
- **代码与数据**：Windows 维护源 `D:/Agent/Chatgpt/SRTP/extension/srtp_lekiwi`；运行脚本 `scripts/run-lekiwi.sh` 同步到 WSL `~/projects/srtp-lekiwi`；上游源码和虚拟环境在 `~/projects/lekiwi`。既有 3 段脚本轨迹为 `~/projects/srtp-lekiwi/runs/scripted-collection/demonstrations.npz`，评价结果为 `evidence/lekiwi/evaluation-20261117/evaluation.json`。
- **已完成与边界**：WSLg 显示、控制、终端键盘输入、物理接触推物、RTX 5060 CUDA、本地 LeRobot 数据及最小行为克隆均有实际证据；3 段脚本轨迹满足暂定平面评价条件，但不是人工专家示范或策略成功率。原版上游 host 未完整通过，已验证的是本项目兼容桥接。
- **恢复建议**：先按 [接手说明](HANDOVER.md#从这里接手) 在实验台开展人工试采。验收选集 `20261126-014834-1c65df52` 供检查既有产物，当前无须重跑导出或训练。原交互终端入口仍可使用。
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

### SRTP 实验台第一阶段

- 已从 Windows 启动入口，通过 Edge 选择已存在的脚本轨迹，并用一次点击完成评价、导出和 GPU 小训练。记录 `20261125-141504-ba834095` 保留脚本来源及原轨迹 SHA-256。三条轨迹满足暂定平面条件，LeRobot v3 导出与回读一致（3 段、702 帧），随后 RTX 5060 用该回读数据训练 200 步，模型重载误差为 0。
- 页面同一记录可打开报告、下载模型。刷新与重启后可重新选择已保存记录，续跑复用已完成步骤。页面发起的 4 秒限时试采保存后可在同一记录评价，标记为键盘采集、未人工复核、无按键输入。验收记录见 [浏览器验收](evidence/lekiwi/experiment-desk-20261125/browser-acceptance.json)。
- 阶段边界：试采仍使用独立终端和 WSLg 窗口。单窗遥操、多段录制、人工示范质量、策略仿真闭环与接触时序记录待后续验证。验收已从页面退出实验台。

### 实验台之前的阶段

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

本轮浏览器测试、仿真和预览已退出，实验台端口和本次预览端口均无监听，临时保活进程已撤销。用户准备试采时，双击 [启动 SRTP 实验台](scripts/启动SRTP实验台.cmd)，打开单窗仿真后点「开始录制并控制」。日常 CLI 入口为 `scripts/run-lekiwi.sh`。

## 下一步

真人试采需确认底盘点动、机械臂微调、看准停手和连录重录是否顺手，并核对示范质量。科研主线的固定初态策略闭环和接触时序仍待建立。汉化文档计划内各阶段已完成。

## 清理核对

已清理本次 skills.sh 检索的临时 npm 缓存。原上游 host 失败日志、早期姿态探针与既有 WSL1 修复记录是必要证据，保留并与正式通过结果区分；没有仅凭日期删除旧记录或当前成果。

11 月 17 日增量后复核：没有可确认已被替代的独立旧文件，原证据和脚本均保留。本轮回归检查临时数据由 TemporaryDirectory 自动清理，未修改或覆盖已有示范/模型。

## 2026-11-18 · Studio 汉化监工与社区资料阶段

- 用户指定反重力实现、Codex 监工与关键检验；随后明确先收集社区资料。当前只完成资料阶段，不把八章文档已完成解释为界面补丁已完成。
- 已查询反重力模型并派发 Gemini 3.8 Flash High；无交互 command 权限被拒后无代码交付，未绕过或扩大权限。会话 ID 与结果见资料说明和 sources.json。
- 本机 Python MuJoCo 为 4.0.1；原始 WebViewer 成功打开，原生菜单与底层面板为英文；Control API shutdown 返回 200。未改全局环境/WSL，无新补丁、Git 提交或上传。
- 当前 5 小时剩余 22%、周剩余 50%（阶段开始读数）；没有使用重置额度。远端 Git 查询遇 Schannel 凭据错误，未确认当前远端差异，本地任务开始时干净。
- 证据：evidence/studio-zh-community-20261118/sources.json；委派原始日志在 work/studio-zh-supervision/。下一阶段首个动作是解决反重力无交互命令授权方式，并在隔离副本验证 CJK 字体接入；不自动重放被拒命令。
- 清理核对：仅收回本次临时测试场景和检索中间文件；既有技能包、文档、失败证据与成果保留，未发现可确认符合旧版本清理条件的额外文件。

## 2026-11-18 · 反重力临时许可验证与容量失败收尾

- 已完成：会话级精确命令许可实跑退出0；全局反重力配置和Studio全局32个相关文件哈希不变。
- 未完成：字体接入、菜单汉化、语言切换、补丁运行和撤销验收；没有修改技能维护源/部署镜像/ZIP。
- 失败：High两次503无容量，同会话改Medium仍503，按重试限制停止。临时脚本覆盖错误已处理；主会话哈希校验大小写格式差异已修正。证据见 evidence/studio-zh-community-20261118/delegation-check.json。
- 进程：本轮High/Medium均已退出，未启动新测试服务器，无保活。临时settings文件与可再生探针已清理，全局权限未改。
- 额度：五小时窗口自然重置后剩余100%、周48%（进入原型前读数），未使用reset credit；停止原因是外部模型容量。
- 恢复：先读 work/studio-zh-supervision/implementation-report.md；容量恢复后续接240db338-82b4-4234-8da9-332e960ff705，直接推进字体原型。用户本次具体命令授权持续有效，不重复询问；每次仅生成随进程生效的许可。
- 清理：仅删除本次可再生探针与临时许可文件；旧成果、源码与必要失败日志保留，无可确认符合替代清理条件的其他文件。

## 2026-11-18 · 用户额度截图后的调用审计

- 截图显示反重力Gemini周/5小时额度各98%剩余；历史错误无额度耗尽证据，不能把503容量与账号额度混同。
- 程序入口、模型解析、登录、临时权限与会话续接均有有效记录。Medium报503后仍有agent_response及write_file步骤；前次“持续不可用/尚无实现步骤”的概括已在审计中修正，补丁仍未产出。
- 两次新建High纯回复检查（90秒、3分钟）均内部print timeout，退出0/SUCCESS、空回复、无工具事件；不能据SUCCESS判断通过。原始日志与结果在 work/studio-zh-supervision/call-audit/，结论见 docs/MUJOCO_STUDIO_CALL_AUDIT.md。
- 本轮首测参数组合有mode被忽略警告，去掉该组合后复测仍超时；没有依据归因为参数组合或额度。历史另有EOF，具体上游/传输/客户端因素尚未隔离，不做第三次同类调用。
- 两次诊断进程均自然退出，无测试服务、无保活。恢复首个动作是取得一次真实回复成功，再以已授权的临时具体命令续接补丁原型；不重复询问授权。
- 清理核对：诊断入口、结果和失败日志为本次可复现证据，保留；既有成果没有新增可确认替代关系，不删除。

## 2026-11-18 · 按官方与社区记录修复调用

- 原因依据：本地“latest”缓存为10月29日，实际调用1.4.10且禁用自动更新；官方当前Windows清单为1.5.11。官方后续版本明确修复超时假成功、失效HTTP/2连接和部分代理慢响应问题。
- 实现：任务隔离目录安装1.5.11并核对官方SHA-512；新增 scripts/run-antigravity-task.py 与集中运行配置。直接落盘原始日志，检查进程退出、finished_reason、stderr超时/AGY_ERROR、拒绝动作及非空回复；不自动重放任务。
- 验证：真实High调用118.57秒完整返回SRTP_CALL_OK，无工具/超时；1秒有意超时返回CLI退出3、ERROR、finished_reason=print_timeout，调用入口正确返回未完成。旧版真实超时日志、新版partial样例及正常/错误回复判定检查通过。
- 范围：只切换本项目任务入口，未覆盖共享Agent协作旧程序；global-config、cli-settings、agentapi三个文件哈希不变。没有删配置、重登录或修改全局网络。此次成功不证明历史所有停顿均有同一原因。
- 证据：evidence/studio-zh-community-20261118/runtime-repair.json；说明 docs/MUJOCO_STUDIO_CALL_AUDIT.md。原始运行日志在Git排除的 work/antigravity-runs/，运行包在排除的 repair/runtime/。
- 进程与恢复：两个检查进程均退出，无常驻服务/保活。下一步直接用新入口及已授权临时settings续接反重力字体/菜单原型；不要再直接使用旧CLI路径，不重跑已通过目录许可测试。
- 清理：删除本次确认无变动的临时全局配置备份副本；保留校验值、官方清单、旧失败证据与共享旧程序（仍供其他入口使用）。无其他可确认符合替代清理条件的旧文件。

## 当前Studio汉化进程与恢复（2026-11-19）

正式1.0.4当前约定交付已完成，无待补GUI检验，无运行模型/测试服务及保活。日常入口见docs/MUJOCO_STUDIO_ZH_PATCH.md；无需重跑已通过检查。若扩展C++内部汉化或其他版本，需另定范围。预览与早期失败证据按阶段记录保留。

## 2026-11-19 · 汉化预览交付与GUI复验阻塞

- 交付：codex-robotics-skills-studio-zh-preview.zip，1.0.4-preview；维护源新增studio_zh.py并集成启动，配开放许可字体和资产许可。C++内部控件仍为英文。
- 角色：反重力写主菜单/窗口翻译代码与自检；主会话修复重复语言项、环境恢复边界及启动清理顺序，替换字库并独立检验。无最终GUI验收前不覆盖.agents正式安装及原ZIP。
- 已验证：实际中文菜单/侧栏、图标与3D；362原字符+270中文字形无缺字；原生ImGui中英ID相等；Seed状态保留、Hot-Reload处理器实际执行；六组恢复/版本/禁用/每帧去重边界检查通过；预览ZIP逐项与源文件一致，全局MuJoCo32文件未变。
- 未完成与阻塞：修正后的按钮双向点击、菜单/暂停操作及关闭补丁后的GUI画面。电脑工具Transport closed，重连失败，已异步请求恢复；未用逻辑检查冒充GUI通过。
- 失败记录：实现准备探针耗时偏长后收拢；自检命名空间导入冲突已修正；MSYH试验子集缺269原字符，已换开放字形；字体竖排表合并失败已处理；反重力续接终端ERROR仍指Medium503，本轮日志未见对应新错误，疑似历史会话状态沿用，未改写为SUCCESS。
- 证据：evidence/studio-zh-community-20261118/preview-acceptance.json，及同目录font、boundary、native-id、原始截图记录；完整范围见 docs/MUJOCO_STUDIO_ZH_PATCH.md。
- 进程/清理：模型调用和GUI测试服务均退出；清理临时测试场景、运行缓存、字体源中间文件及临时settings，保留来源哈希、构建脚本、预览包和失败证据。正式旧版仍有效且被入口依赖，不删除。

## 2026-11-19 · 正式1.0.4验收完成

- 恢复电脑操作连接后，只补剩余GUI检验。实际按钮完成中文→英文→中文，只有一个语言项；中文View菜单隐藏Inspector，Shift+Tab恢复；Pause/Run停止并恢复推进；关闭补丁后恢复原生英文且移除语言项，3D/图标正常。
- 状态证据：暂停时实时131.218，英文切换后全部qpos与时间不变；恢复运行后实时推进。首个恢复断言使用了缓存context而失败，改用fresh=1重新取证，保留事实，不改验收口径。
- 部署：版本1.0.4，正式安装52文件与源一致，正式ZIP60文件与源一致；安装入口3次sync有界启动退出0。全局MuJoCo32文件仍未变。未上传或提交。
- 证据：evidence/studio-zh-community-20261118/final-acceptance.json与最终中英/禁用截图；说明docs/MUJOCO_STUDIO_ZH_PATCH.md。
- 进程/清理：本轮GUI及安装检查进程均退出，无保活。清理本次独立测试场景、runtime/session及截图提取临时脚本；保留最终证据。当天preview尚未满足旧文件删除条件，保留阶段交付；正式旧ZIP同名更新，旧版由Git历史恢复。不删除其他方向成果。

## 2026-11-19 · 一键开启/关闭入口

- 用户确认采用“开启汉化启动 / 关闭原生汉化启动”两个双击入口，保留运行时语言按钮和示例独立语言开关。入口在项目安装scripts/目录，默认工作区为用户目录mujoco_studio_default；支持-WorkspaceDir/-Port/-NoBrowser。
- 反重力仅改启动PowerShell并新增两个CMD；主会话修正默认路径引号，增加缺省变量存在性判断和显式恢复。仅为本次Python启动设置原生补丁开关，不写系统/用户持久环境。
- 8项原生PS/CMD执行检查通过，使用记录用Python子程序接收实际参数和环境；无GUI/服务启动，不重跑未改动的MuJoCo功能。包含中文/空格路径、默认含空格用户目录、继承/未设置、错误退出恢复。初次受限目录权限失败改为正常Windows环境检查，未修改系统权限；首轮失败保留。
- 1.0.5源/安装54文件、正式ZIP62文件一致。证据one-click-check.json、one-click-first-check.json、one-click-acceptance.json。无未完成项、无模型/测试进程或保活。后续直接双击入口使用。
- 清理：已移除本次权限异常留下的隔离临时目录，其余测试夹具自动回收；保留可复现检查脚本和必要失败记录。当天旧preview及既有证据不满足删除条件，保留。


## 2026-12-01 旧文件清理

本轮删除 1 份旧文件，共 3,377,707 字节。仅旧预览ZIP有明确正式替代关系；其他训练、试采、预览与失败验收原始证据保留，WSL运行数据未访问。

- `codex-robotics-skills-studio-zh-preview.zip` 已退役。

精确清单、替代证据与回执见 `C:\Users\123\Documents\Codex\2026-10-29\bian\outputs\2026-12-01`。
