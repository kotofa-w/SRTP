# LeKiwi 实验台优化与后续研究建议

## Windows 独立客户端方案

2026-12-13 · 已实现首轮预览原型。[当前验收结果](../02_STATUS.md)记录适用范围。以 [V28 源码](https://github.com/kotofa-w/SRTP/commit/5885d6a5cd5bca8e6b36e3ebcceb27ce801f68f0) 和[性能对照](../evidence/lekiwi/v28-preview.json)为基线。网页版保留独立入口，桌面原型在 `codex/desktop-preview` 分支开发。2026-12-14 已接入[原生实验台](../HANDOVER.md#从这里接手)，下方命令仅运行独立预览测试。

### 复现原生预览

在项目根目录用 PowerShell 运行。沿用 WSL Ubuntu-24.04 的 `~/projects/lekiwi/.venv`，Windows 使用 Python 3.13。已有虚拟环境时跳过前两行。每次运行都在 `work/desktop/` 下新建临时目录，退出后清除模型和姿态副本。离线播放也要先由 WSL 生成姿态。

```powershell
python -m venv work/desktop/.venv
work/desktop/.venv/Scripts/python.exe -m pip install mujoco==3.3.6 PySide6-Essentials==6.12.1 psutil==7.2.2
$python = 'work/desktop/.venv/Scripts/python.exe'
& $python -B scripts/desktop_preview.py --hidden --live --mode grasp --seconds 8 --snapshot work/desktop/grasp.png
& $python -B scripts/desktop_preview.py --hidden --benchmark --report work/desktop/local.json
& $python -B scripts/desktop_preview.py --hidden --live --benchmark --report work/desktop/live.json
& $python -B scripts/desktop_preview.py --input-test --report work/desktop/native-input.json
wsl.exe -d Ubuntu-24.04 --exec bash -c 'export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/extension:$HOME/projects/lekiwi/packages/lekiwi_teleoperate"; "$HOME/projects/lekiwi/.venv/bin/python" -m unittest discover -v -s extension/tests -p test_desktop_source.py'
```

隐藏模式将测试进程的 CPU 和 GPU 调度优先级设为低于正常，不改变其他程序或系统的调度设置。隐藏窗口默认帧缓冲可能读出黑屏，因此先在同尺寸离屏缓冲绘制并校验首帧，再复制到隐藏窗口，通过单个 OpenGL 同步对象检查 GPU 是否完成，统计成功的 WGL 交换。等待期间 Qt 仍能处理按键和续控事件。输入测试中画面停滞超过 250 ms 会停止控制，WSL 仍保留独立的 250 ms 超时停轮。报告中的 CPU 和内存仅覆盖 Windows 预览进程，GPU 是整卡占用。交换间隔按不同姿态序号计算，`complete` 表示时长及轮数完整，`passed` 还要求三轮均达到下文的交换指标，且跨轮没有超过 100 ms 的停顿。隐藏模式无法确认显示器实显或前台窗口的流畅度。

创建模型绘制资源前，窗口清空并交换三次空缓冲。这部分时间记录在 `context_setup_ms`，不产生姿态样本。原有 10 秒预热和各轮计时保持不变。

若有停顿，先查看 `long_gaps`。其中 `at` 是从开始播放起的秒数，前 10 秒为预热。`phase_max_ms` 记录该间隔内各步骤单次最长用时，`draw_submit` 已包括场景更新、渲染、复制和提交，不能把各项相加。渲染调用超过 50 ms 时另记 `render_thread_cpu`，用于区分线程计算与等待，Windows 的 CPU 计时粒度使它可能略大于墙钟耗时。实时报告还给出接收频率和最长接收间隔。

需要手动查看时，运行 `& $python -B scripts/desktop_preview.py --live`。默认推物，夹持加 `--mode grasp`。中键拖动环绕，滚轮缩放，Home 恢复视角，Esc 退出。自动运动只用于预览，录制仍用 V28。地面反射关闭，保留阴影。[推物](../evidence/lekiwi/desktop-push.png) · [夹持](../evidence/lekiwi/desktop-grasp.png)

以下是旧版延迟对照的历史口径。保留的 `benchmark-v28-input.py` 依赖历史 Git 提交、Windows Edge/Playwright 和旧查看器缓存；它不是当前公开 ZIP 的安装或验收入口，当前版没有复验这条旧诊断。

延迟对照复用同一组 40 次 W/S 交替按键，夹持场景，预热 10 秒。网页脚本使用装有 Playwright 的系统 Python、本机 Edge 及已有 V28 查看器缓存，隔离解压 `fd13db7`。两端都用 Windows 单调时钟，从派发按键计时。网页测到整周期命令回报和查看器时间线通知，原生测到首个受影响的半周期回执和对应的缓冲区交换。两者的终点不同，不能据此推算显示器端到端延迟。

### 离线核对长帧与回执

在项目根目录运行。前两条只读取已有 JSON，不启动 WSL 或窗口。第三条用原生预览环境做单元测试，渲染与时钟用模拟值，不做性能验收。

```powershell
python -B scripts/desktop_stalls.py
python -B scripts/desktop_stalls.py evidence/lekiwi/desktop-live-1213.json evidence/lekiwi/desktop-live-swap-1213.json
& work/desktop/.venv/Scripts/python.exe -B -m unittest discover -s extension/tests -p test_desktop_stalls.py -v
```

- 默认读三份 `*-swap-1213.json`。本地长帧在第 1 轮移臂，实时长帧在第 2 轮底盘运动。另一次实时测试与保留版超限前的上次交换都在约 192.035 秒，值得在 190–193 秒附近对照 CPU 栈与驱动事件，不能据此判为同一原因。`previous_swap_s` 由已舍入的 `at` 和 `gap_ms` 反推，不是渲染开始时间；`intervals: null` 表示老报告没有分段记录。
- 新报告的 `measurement_max_ms` 在第 10 秒至第 550 秒连续计算，不在 190、370 秒处截断。例如横跨换轮点的 160 ms 停顿，分轮可能只看到两个 80 ms。未完整测完或旧报告缺该字段时，离线摘要显示 `null`，保留原判定。不要用包含预热的 `total.max_ms` 代替。
- 独立输入短测中，40 次回执对应的首个姿态均被交换。按每次按键求「交换时刻 − 回执到达时刻」再统计，P95 为 4.147 ms，不是两列 P95 之差，也不代表长帧期间的控制延迟。
- 新跑 `--benchmark` 时，每个超限区间的 `longest_render` 只配对其中耗时最长且超过 50 ms 的一次渲染。用 `pid`、原生线程号 `tid` 和 Windows `perf_counter` 秒数 `start_perf_s/end_perf_s` 对齐同次采样。墙钟与线程 CPU 的差值不能指定等待原因。`pose` 与 `latest_before/latest_after` 为 [复位代次, 序号]；后两项仅表示调用前后 Windows 接收线程已交出的最新姿态，本地回放为空。旧报告不补造调用记录。

### 先验证原生视口

V28 网页时间线约 30 次/秒。隔离试验每秒发布约 60 个姿态时，WebGPU 取帧约 40 次，尚未定位瓶颈。第一轮只交付一个能加载真实整机、播放运动、环绕、复位和输出性能记录的 Windows 窗口。无需浏览器或 WebView。

1. 核对 WSL 侧 MuJoCo 版本、模型 XML、网格和纹理依赖。用隔离 Windows 环境验证同版本 MuJoCo、PySide6、OpenGL 上下文和实际 GPU。先加载推物场景，再验证夹持场景。模型文件只在本机使用，按名称和哈希核对资源，避免依赖 WSL 绝对路径。
2. 用 PySide6 的 `QOpenGLWindow` 承载 MuJoCo 原生 `mjv_updateScene` 与 `mjr_render`。渲染线程独占上下文和显示用 MjData，按实际像素尺寸更新视口。先以本地预生成的 60 Hz 真实姿态序列计时，隔离绘制成本。复查 V27 夹爪凹槽、轮组、底盘孔位与深色支架。
3. 接入 WSL 实时源。复用 [Simulation](../extension/srtp_lekiwi/simulation.py) 和 [LiveSession](../extension/srtp_lekiwi/live_session.py)，WSL 独占物理、控制和写盘。启动时核对模型指纹、关节顺序和维数。单独的本机二进制通道传会话号、复位代次、序号、仿真时间、qpos 及场景所需的动态状态。Windows 端只保留最新完整快照，调用 `mj_forward` 更新显示，不回写物理。控制和保存走独立可靠通道，沿用现有命令与回执。
4. 每个 30 Hz 控制周期沿用同一动作，将原有 33/33/34 个毫秒物理步按累计时间拆成两段，均匀发送中点和终点。每周期仍只记录一次。暂停、复位、切场景和断线时清除过期快照。相同动作序列逐帧比较整周期状态、动作、时间戳和接触结果；出现差异先查步数与指令边界。

### 建议验收与分流

- 在同机同尺寸下分别测试本地序列与 WSL 实时源。记录显卡、刷新率、分辨率、缩放及垂直同步。预热 10 秒，连续运动、移臂和环绕各 60 秒，重复三轮。按窗口交换与姿态序号统计，剔除重复姿态，另列掉帧、最长停顿、CPU、GPU 和内存。能用 PresentMon 时核对系统呈现事件，缺少实显数据时明确标注。
- 目标为每轮平均每秒至少 58 个不同运动样本完成交换，帧间隔 P95 ≤ 22 ms，无超过 100 ms 的停顿。控制与记录维持 30 Hz。用同一脚本复测 V28 和原型，分别量按键到命令、按键到首个对应画面，使用同一 Windows 时钟，避免跨系统时钟相减。输入延迟 P95 应不劣于同条件 V28。
- 用户已接受当前帧率，保留阴影设置。超过 100 ms 的绘制停顿按上述分段计时排查。仅实时源未达标时分段测物理推进、传输、解包与绘制排队。出现控制退化或轨迹差异时保留 V28，先修复再扩展。首轮输出对照数据、运行截图、可复现入口和是否继续的结论。

### 通过首轮后

| 阶段 | 交付与验收 |
| --- | --- |
| 操控 | 默认大视口、可折叠侧栏、底部录制与停轮。沿用键盘、Shift、Xbox LB 和 X、中键绕上层圆盘、复位恢复视角。分别检查模拟手柄与实体手柄，失焦、掉线、画面停滞与切换控制源时停轮，恢复后手动取控。 |
| 采集与回看 | 隔离目录跑通推物和夹持的录制、暂停、续录、保存失败重试、复位重录、审核及导出。复用原有数据格式与选集规则，核对帧数、时间戳与旧轨迹回读。保留旧 RRD 网页回看入口直到兼容性确认。 |
| 分发 | Windows 启动器检查 WSL、模型和 GPU，明确显示缺失项。测试冷启动、长时录制、退出释放进程及回退 V28。禁止两个前端同时持控同一会话。 |

## 原网页优化与研究建议（历史基线）

2026-12-03 · 原提案以 SRTP 实验台 V12 `4c4d4fc` 为基线。V13–V14 已完成的对照与当前待验证项见[项目状态](../02_STATUS.md)和[接手文件](../HANDOVER.md)。本文保留原试验规模、路线和门槛建议。

## 建议顺序

**原提案优先做实验台性能和操作验收。** 实时重连与目录冷扫减阻已在 V14 就位，正式配置也已实测回收和恢复。长时真人操作与偶发撤控的逐心跳归因待现场证据。直线推物已完成固定初态闭环冒烟，方块初始横移 ±10 mm 会使已有 BC 在不同判据上失败。[当前状态](../02_STATUS.md) · [偏移对照](../evidence/lekiwi/straight-push-rollout-20261208.json)

截至目前，V12 的 7 分 50 秒录制保存并回读了 14,748 帧，未触发查看器内存回收，操控为间歇输入。226 帧选集完成 RTX 5060 上的 200 步训练，两段轨迹均未达暂定推物条件。另有三段同一初态下、速度不同的脚本轨迹符合平面条件，可作为起点。现有轨迹评价只检查运动学指标，物理接触和闭环成功率需要新增证据。 [V12 验收](../evidence/lekiwi/rerun-webviewer-v12-20261203.json) · [训练验收](../evidence/lekiwi/experiment-desk-training-20261203.json) · [直线推物协议](EVALUATION.md)

## 一、实验台性能和操作优化

| 顺序 | 先查什么 | 本轮验收 |
| --- | --- | --- |
| 1. 预览与取控 | 按现有断点在独立实例复现旧时序淘汰，检查预览落后、刷新与重连 | 有实际淘汰证据。画面异常时正确撤控，底盘指令归零。画面恢复后可手动取控，轨迹能保存并回读 |
| 2. 输入与采集操作 | 真人走一遍打开、取控、点动、纠偏、停轮、保存、复位续录和回看。复查 Q/Z 联按及随后 ArrowUp、LB 切换与失焦 | 同一 V12 场景改前改后对照。短按及切换动作可核对，撤控保护通过，保存回执指向实际回合。记录卡住的步骤与复现条件 |
| 3. 状态查询尾延迟 | 对齐 `/api/state` 冷读、`/api/live` 往返、实际动作和保存回执的时间，判断长尾是否影响正在操作的页面 | 同一记录集报告冷热状态查询及操作延迟。若证实干扰，改造后复测同一场景，并确认保存后的清单更新、外部变更发现和原选集状态 |

**性能先定位到链路。** V12 在 39 条实验记录、35 条轨迹的样本中，`/api/state` 缓存命中中位 3.1 ms，到期重读约 1.5–1.6 s。源码显示全量状态查询在服务端锁内重扫，而 `/api/live` 是独立请求入口。暂未测出冷读是否影响输入、停轮或保存。先观察冷读与真实操作的重叠时段。若干扰成立，优先把控制或保存所需的状态与全量清单刷新拆开，或缩短目录扫描持锁时段，按测量结果选一处修。 [状态查询取样](../evidence/lekiwi/experiment-desk-state-cache-20261203.json) · [实验台服务](../scripts/experiment-desk.py)

**先验证一次真正的旧数据淘汰。** Rerun 0.39 提供 WebViewer `memory_limit` 选项。按现行官方文档，对无法按需重读的实时流达到限制后会淘汰旧数据，静态数据和实体组件的最新值会保留，具体表现需在 V12 验证。V12 的 `600MB` 查看器预算、WSL 的 `16 MB` 服务端历史、WASM 线性内存和 Edge 私有内存口径各异。用旧时序范围被截短或 Viewer 明确记录淘汰作证据，并分别记录内存指标。 [Rerun 0.39 更新日志](https://rerun.io/docs/changelog/changeset-0-39) · [内存限制](https://rerun.io/docs/viewer/performance/limit-ram) · [性能诊断](https://rerun.io/docs/viewer/performance/diagnose-performance)

在同一隔离场景做一组常规预算与一组低预算对照，保持 0.39.0 Viewer、0.26.2 服务与 SDK、16 MB 服务端历史、视角和预览节奏一致。用持续动态记录诱发淘汰，先确认低预算确实传入，再看最新几何和时间轴是否继续更新、刷新后能否重连原仿真、保存轨迹是否连续并可回读。同时核对页面已见帧、服务端发布帧及控制状态。有卡顿时，按现有 30 步保护核对撤控与底盘归零，恢复后需要显式取控。只触发低预算时，把结论限定在该条件。仍无法触发时保留现象，先复核配置和 Viewer 指标。 [V12 验收](../evidence/lekiwi/rerun-webviewer-v12-20261203.json) · [撤控与重连证据](../evidence/lekiwi/live-preview-control-20261203.json)

**真人试采用来找操作问题。** 使用 V12 和现有键位，先试底盘点动、夹爪对位、看到偏差后的纠正及连续保存。拿到实体 Xbox One 后，分别记录 USB 和蓝牙的映射、回中、断连、松开 LB、切回键盘。尚无手柄时先测键盘。第一轮建议录 5–10 个短回合，记下哪里需要多按一次、等待过久或难以判断当前能否取控。若出现丢短按或停轮异常，优先记录页面提示、输入事件、两端帧号和 WSL 动作确认。优先修反复出现、会中断采集或导致误操作的问题。 [接手步骤](../HANDOVER.md#从这里接手) · [开发与验收入口](DEVELOPMENT.md#srtp-实验台) · [既有短按与反馈延迟验收](../evidence/lekiwi/collection-latency-20261202/README.md)

## 二、后续阶段：建立直线推物的物理与策略基线

**先明确任务。** 保留现有世界坐标 `+X` 任务和工程阈值，末帧前进至少 5 cm、采样横偏不超过 2 cm。另记是否发生有效手部接触、接触前后位移、接触中断时长、非手部碰块及结束原因。若研究要求精确停靠，再建立带目标点、停稳时间及超时的协议版本。起点扰动、成功条件和回合时限在比较策略前固定。 [现有直线推物协议](EVALUATION.md)

**先让所有控制器共享同一物理计数。** 目前 `pushing.py` 已逐物理步统计接触，但普通 NPZ 的 30 Hz 状态和动作无法补出接触时序。建议复用现有碰撞体分类，按 1 ms 物理步记录夹爪与方块接触、非手部与方块接触，排除地面，并汇总接触占比与最长中断。若提升到受力判据，再用 `mj_contactForce` 检查接触坐标系中的法向载荷，先用空推、手推与非手部触碰对照确认采样时机和分类。首版可用独立 JSON 记录证据，继续沿用现有 NPZ 和 LeRobot 导出。 [现有推物实现](../extension/srtp_lekiwi/pushing.py) · [MuJoCo 3.3.6 接触力 API](https://mujoco.readthedocs.io/en/3.3.6/APIreference/APIfunctions.html#mj-contactforce)

**两条对照加一条学习跑法。** 先用现有低速脚本验证重置和指标，再做一个读取仿真状态的反馈基线，按接近、接触、低速推进和横向纠偏的顺序工作。平面推物研究给出了接触几何、摩擦和反馈的重要性，LeKiwi 夹爪的实际接触类型仍需用本地证据确认。然后增加一个无界面闭环入口，每个控制周期从当前 `Simulation` 观测重新推理，通过现有 `send_action` 限幅再推进物理。载入 MLP 权重时，用检查点的归一化参数，并按现有状态顺序与单位核对 15 维输入和 9 维动作。记录限幅前后动作和结束原因。 [Stable Pushing](https://publications.ri.cmu.edu/stable-pushing-mechanics-controllability-and-planning) · [Reactive Planar Manipulation](https://arxiv.org/abs/1710.05724) · [仿真适配器](../extension/srtp_lekiwi/simulation.py) · [训练实现](../extension/srtp_lekiwi/learning.py)

**先做小规模可重现试验。** 建议用复现初态做冒烟，再预设约 10–20 个不同初始状态，按相同初态、时限和规则比较脚本、反馈控制和 MLP。当前脚本只改变 `seed` 不会生成初态变化，应明确保存每个初态的实际配置。可先用已有脚本训练检查点走通闭环，并把已训练的 226 帧选集留作流程对照。真人流程顺手后再拟采 10–20 条经人工复核的成功示范，必要时追加带纠偏的回合。原始失败数据可用于诊断，训练选集按回合保留来源、版本和是否复核。训练、验证和最终闭环测试按完整回合及初态集合隔离。首轮报告列出逐回合结果、成功数／总数、失败原因与轨迹，样本仅用于选路线。 [LeRobot v0.4.0 发布说明](https://huggingface.co/blog/lerobot-release-v040) · [LeRobotDataset v3 回合元数据](https://huggingface.co/docs/lerobot/v0.4.3/en/lerobot-dataset-v3) · [robomimic 示范研究](https://robomimic.github.io/study/)

## 三、用失败记录决定下一轮投入

| 首轮观察 | 建议动作 | 进入下一步所需证据 |
| --- | --- | --- |
| 固定初态的脚本或反馈都无法完成直推 | 查重置、推点、速度、接触分类和动作单位 | 在同一协议下能重复得到可解释的成功与失败 |
| 反馈稳定，MLP 接触后失稳，示范缺少纠偏 | 优先补小偏差、复接触与纠偏示范，重跑同一评测集 | 新数据使同类失败减少，并披露训练来源与评测初态 |
| 数据已有纠偏，但同一观测对应不同动作或明显依赖历史 | 先比较带短历史的 BC。再按需要考虑动作分块或状态版 Diffusion Policy | 固定数据、初态和指标，报告成功率、失败模式及控制延迟 |
| 直线结果稳定，接触中断及碰撞已能区分 | 新设一次转向任务，明确转折区、到点标准和允许脱离接触的条件 | 有执行成功的反馈或人工示范样例，并能按阶段定位失败 |

在 robomimic 的研究任务中，最低验证损失不足以选出最佳闭环策略，本项目也应以实际回合评测作为选模型的依据。Diffusion Policy 有状态输入和 Push-T 示例，其二维推子与本项目的移动底盘加机械臂在动作空间和接触几何上不同，可参考滚动时域执行，并在同一评测条件下实测。暂缓图像策略、平台迁移和规模化训练，直到有明确的失败现象需要这些投入。 [robomimic 示范研究](https://robomimic.github.io/study/) · [Diffusion Policy 原论文和项目](https://diffusion-policy.cs.columbia.edu/)

## 接手与决策点

1. **当前阶段优先验收实验台**。复用挂机断点已有回收结果，落地可复现的性能与操作修复，交付改前改后数据、采集中断案例的回归结果，以及真人试采记录或实际设备限制。 [项目断点](../02_STATUS.md#2026-12-03-挂机断点)
2. **科研冒烟**先确认沿用 5 cm／2 cm 工程基线，还是改成精确到点。建议沿用现有协议完成首轮，提交脚本、反馈与 MLP 的同表结果、接触记录和失败样例，再决定补采还是改模型。
3. **扩大任务**在一次转向、连续接触和泛化中先选一个主要研究问题。建议先做一次转向。若课题重点是接触持续性，先固定接触占比、允许间断及计时范围，再决定是否引入转向。

本建议依据仓库状态、源代码、验收记录和所链接的上游文档、原论文整理。试采数量、初态数量和阶段顺序是首轮预算建议，正式采样规模、达标比例与转向任务规格仍需确认。现有数据、模型及新试验产物沿用本地保存方式。 [项目目标与数据范围](../01_PROJECT.md) · [项目当前状态](../02_STATUS.md)
