# 直线推物基线协议

日期：2026-11-17。协议标识：`straight-push-world-x-v1`。

本协议用于已有单方块场景的离线运动学评估，给后续人工示范和闭环控制提供统一入口。当前默认数值为工程基线，尚未确认成正式研究验收标准；转弯、连续接触控制和泛化实验另行定义。 横向扰动的操作入口见[直线推物小规模对照](STRAIGHT_PUSH_PILOT.md)。

## 任务与判定

2026-12-19 起，直推 `rollout` 保存的底盘、箱体位姿及脚本终态与当前 `qpos` 对齐，`first_hand_contact_s` 取首次接触求解的步首，较旧标签早 1 ms。原控制器仍使用上一求解时刻的几何量，见新报告的 `metadata.pose_timing`。原直推回归保留固定 33 ms 控制间隔，234 拍共 7,722 个物理步。与采用累计取整的连续推物和桥接进行比较时，按实际时间戳对齐。

### BC 自动停车

`rollout` 对 BC 检查点默认启用基于仿真观测的停车控制。方块相对首帧沿世界 X 的进度首次达到目标时，停止请求模型动作，保持上一周期机械臂目标，底盘三个指令持续归零直到评测结束。没有提前截断轨迹。加 `--no-auto-stop` 可复现纯模型结果。直接调用通用脚本策略接口 `rollout()` 仍默认关闭。该逻辑不介入手动采集。

在原直推条件上，`rollout.json` 的 `auto_stop.task_passed` 还要求终态达到目标、采样与终态最大超调不超过 5 mm，末 10 个完整控制周期均已触发停车。此期间底盘及方块平面位置相对窗口首帧的最大距离各不超过 0.5 mm，底盘偏航角跨度不超过 0.1°。同时检查终态横偏。触发帧从 0 开始，未触发记为 null。该实验判据与原离线平面指标分开报告。

### 对正后辅助前进

在直线推物 `rollout` 命令中加 `--forward-assist`，或给 `rollout_checkpoint` 传 `forward_assist=True`。默认关闭，不能与 `--no-auto-stop` 同用。启用时，若仿真方块与底盘世界 Y 坐标差的绝对值小于 3 mm，将底盘前进指令下限设为 44 mm/s，包括模型给出零速或倒车时。横移、转向和机械臂仍由模型控制。达到目标后自动停车优先，辅助不再执行。

仅用于世界 +X 直推、初始朝向接近零的仿真。横差和速度取自示范控制器及最低对正速度。该混合策略使用仿真真值，启用时 `rollout.json` 的 `metadata.forward_assist` 为 true，报告结果时与原模型加自动停车分列。

### 偏航与爪端对位辅助

在直推 `rollout` 命令中加 `--alignment-assist`，或给 `rollout_checkpoint` 传 `alignment_assist=True`。默认关闭，与 `--forward-assist` 互斥，要求自动停车。启用后 `metadata.alignment_assist` 为 true。该模式使用 MuJoCo 真值，仅用于近零偏航、沿世界 +X 的仿真推物。

底盘转速取偏航角的 −4 倍，限幅 ±20°/s。横移指令取方块中心与[当前 TCP](END_EFFECTORS.md#夹爪基线和统一坐标) 的世界 Y 差乘 4，限幅 ±60 mm/s。偏航绝对值达到 1° 或 TCP 横差达到 3 mm 时，以 12 mm/s 接近。对正后将模型前进指令限制在 48–56 mm/s，剩余距离不超过 10 mm 时降到 30 mm/s。机械臂沿用模型输出。触发停车后所有底盘指令归零，沿用原验收标准。报告时单列此混合控制结果。

### 固定臂姿下估算爪端位置

使用 `--estimated-alignment` 或 `estimated_alignment=True`，默认关闭，与另外两种辅助互斥，要求自动停车。报告写入 `metadata.estimated_alignment=true`。对位控制只用已有状态，以底盘世界 Y 加上标称前伸量（夹爪 0.320 m、默认推板 0.340 m）乘以底盘偏航角的正弦估算 TCP 的世界 Y。320 mm 取自标准推物初态约 319.83 mm 的水平前伸距离。其余控制和验收与偏航与爪端对位辅助一致。

这项近似仅适用于当前直推臂姿。控制器不读取 TCP 几何坐标，场景初始化、碰撞判定及误差评测仍使用仿真几何。底盘和方块位姿仍来自仿真，未验证真实传感器输入。

### 停车后渐进卸力

仅夹爪支持本节卸力和下节依赖它的滤波；推板不可直接沿用该标定。在 `--estimated-alignment` 后加 `--unload-stop`，或传入 `estimated_alignment=True, unload_stop=True`。默认关闭。底盘仍在达到目标时锁定零速。以触发前的机械臂目标为基准，超过目标 0.5 mm 后开始调整肩抬升和腕俯仰，超出 2.5 mm 时请求完整调整量（−0.45° 和 +1.25°）。中间按比例插值，每周期最多增加完整量的 4%，同一回合不回撤。此时固定臂姿估计不再参与控制。报告中 `metadata.unload_stop` 为 true。卸力不要求完全脱离方块。

本地扰动实验可通过 Python 的 `control_observer(state, frame)` 回调返回修改后的 15 维状态。只支持估算对位。控制、位移基准和停车触发使用该观测，NPZ 状态、物理接触和任务成败使用未扰动的仿真记录。报告标记 `metadata.modified_control_observations`，具体扰动参数和种子另存实验计划。

### 自适应位移滤波

使用 `--estimated-alignment --unload-stop --filtered-stop`，或同时传入 `estimated_alignment=True, unload_stop=True, filtered_stop=True`。默认关闭。仅适合方块在前 30 个控制周期内静止的直推场景。前 30 帧用于估计方块世界 X 的波动，采满前不触发停车。

若标准差达到 0.1 mm，用前 30 帧均值作起点，最近 3 帧均值作当前位置，连续 2 帧的滤波位移都达到目标后锁定停车。减速与卸力也使用该位移。波动低于阈值时沿用首帧基准和单帧触发。报告中的 `metadata.filtered_stop` 表示请求该功能，`auto_stop.filter_active` 表示本回合实际启用滤波。滤波不修正传感器延迟，也不改变验收轨迹和阈值。

### 直线推物

本节脚本推物与既有闭环基准沿用 `simulation.py` 的 8 cm 方块，质量 0.08 kg，摩擦参数为 `0.5 0.005 0.0001`。网页实验台可切换推物 80 毫米和夹持 30 毫米场景，录制元数据记下尺寸与场景。脚本初始臂姿态和物体位置由 `pushing.py` 定义，三段数据只有指令速度不同。

期望物体沿**世界坐标 +X** 前进。每个 episode 以第一帧物体 XY 为相对起点，默认要求末帧 X 进度至少 0.05 m，且所有采样帧的绝对 Y 偏移均不超过 0.02 m。`planar_target_met` 只表示满足这两项条件，允许超出最小前进距离，不判断精确到点、物体朝向、接触、安全性或物理有效性。参数应在实验前固定，不能为了已有结果通过而调整。

物理推物仍需另行满足 `pushing.py` 的真实手部接触、无初始重叠、无非手部碰撞及无外力/运行中物体位置改写条件。仅凭 NPZ 位置无法复核这些条件，因此报告的 `physical_contact_verified` 固定为 `null`，不推断为通过。

## 输入与指标

使用现有 NPZ 契约：`states[N,15]`、`actions[N,9]`、`timestamps[N]`、`episode_index[N]`；物体 XY 位于状态第 9、10 列（从 0 计数）。所有数组须有限且长度一致，episode 为非负整数、帧连续，每段至少两帧、时间严格递增。时间可在不同 episode 重置。

| 指标 | 定义 |
| --- | --- |
| forward_progress_m | 末帧 X − 首帧 X |
| final_lateral_offset_m | 末帧 Y − 首帧 Y，保留符号 |
| max_abs_lateral_offset_m | 全段相对首帧 Y 偏移绝对值的最大值 |
| horizontal_displacement_m | 首末 XY 的欧氏距离 |
| sampled_path_length_m | 相邻采样 XY 距离之和 |
| sampled_backward_travel_m | 相邻采样 X 负向位移绝对值之和 |
| mean_sampled_speed_m_s | 采样路径长度 / 首末仿真时间差 |
| straightness_ratio | 首末距离 / 采样路径长度；完全静止时为 null |

以上路径和回退量仅基于采样点，不代表逐物理步的运动连续性、接触连续性或抖动。轨迹在每个控制周期步进前记录，末帧没有覆盖最后一个周期；因此指标与 `pushing_metrics.json` 的逐物理步终态值可能略有差异，不改写旧证据。

## 运行与复现

Windows 终端运行；每次选择尚未包含 `evaluation.json` 的输出目录：

```bat
wsl.exe -d Ubuntu-24.04 --exec bash .//scripts/run-lekiwi.sh evaluate --dataset <linux-home>/projects/srtp-lekiwi/runs/scripted-collection/demonstrations.npz --output <linux-home>/projects/srtp-lekiwi/runs/evaluation-new --target-distance 0.05 --lateral-tolerance 0.02
```

报告写入 `--output/evaluation.json`，保留输入绝对路径、SHA-256、参数、数据来源和逐 episode 指标；输出存在时报错。不会启动仿真、训练或网络上传。

最小回归检查使用现有 WSL 环境，覆盖直线、偏离后回归、回退、时间异常、非有限值、维度错误、episode 交错及防覆盖：

```bat
wsl.exe -d Ubuntu-24.04 --exec <linux-home>/projects/lekiwi/.venv/bin/python .//scripts/check-lekiwi-evaluation.py
```

## 已有数据的基线结果

证据：`evidence/lekiwi/evaluation-20261117/evaluation.json`。读取已有 702 帧，不重新采集或训练。输入 SHA-256：`2f459899b96f24ad7e5fdf95d58d6c5be29b4eccb7bd6330ba3dde28ec4de546`。

| Episode | 前进距离 cm | 最大横向偏移 mm | 采样回退 mm | 满足平面条件 |
| --- | --- | --- | --- | --- |
| 0 | 6.5516 | 0.1618 | 0 | 是 |
| 1 | 8.5934 | 0.2317 | 0 | 是 |
| 2 | 10.7031 | 0.1513 | 0.0850 | 是 |

每段 234 帧，首末采样时间差 7.689 秒。这是确定初态下脚本轨迹的描述统计，不能用作人工专家质量、学习策略成功率或泛化证据。

### 训练前检查：方块初始横向位置与输入尺度

在 WSL 项目根目录运行，用实际训练的 NPZ 和种子。只读本地数据并向终端输出 JSON，不加载模型，不启动仿真。下例对应[既有训练记录](../evidence/lekiwi/training_metrics.json)的路径和种子。

```bash
~/projects/lekiwi/.venv/bin/python -B scripts/lekiwi_input_coverage.py \
  --dataset ~/projects/srtp-lekiwi/runs/dataset-verified/lerobot-roundtrip.npz \
  --seed 0 --y-offset-mm -10 0 10
```

先核对 `dataset_sha256` 和原档，再核对回合编号与帧数。历史训练使用回合 0、1 的 468 帧，回合 2 的 234 帧仅用于验证。当前检查与训练共用初态关联分组 `initial_groups`。同起点的三种速度只有一个组，不报告验证成绩。选集需保留原轨迹、元数据与清单，单独检查无旁证数组不能证明训练资格。

`excluded_stop_frames` 计入已识别的录制停机末帧、连续推物运行器的停稳命令与末观测。不能从动作数值为零推断主动停车。

- `episode_starts` 列出每回合首个采样状态；`train_object_y.initial_range_mm` 和 `distinct_initial_values` 只看训练回合首帧的世界坐标 Y，按 float32 精确值去重，不代表独立场景数。
- `frame_std_mm` 为有效训练帧的世界 Y 总体标准差。此诊断的分母下限为 0.001 mm。`normalized_delta` 为横移量与该分母之比。实际 BC 在底盘相对坐标下拟合尺度，见 `learning.py`。

可用同一 Python 运行 `-B scripts/check-lekiwi-evaluation.py`。合成例中训练初始 Y 相同，逐帧标准差仍为 0.05 mm，横移 10 mm 对应世界坐标诊断值 200。该值仅用于核对统计口径。

## 固定初态 BC 闭环

`rollout` 使用现有训练检查点，在无界面的 MuJoCo 实例中从共享推物初态启动。每个控制周期读取刚生成的仿真状态，用训练时保存的归一化参数做 CPU 推理，并经现有动作限幅推进物理。指定尚不存在的输出目录：

```bash
bash .//scripts/run-lekiwi.sh rollout \
  --checkpoint ~/projects/srtp-lekiwi/runs/training-verified/bc/bc_model.pt \
  --output ~/projects/srtp-lekiwi/runs/rollout-new
```

默认执行 234 个控制周期，每周期 33 个 1 ms 物理步。`trajectory.npz` 保留采样状态和实际限幅后的命令，`evaluation.json` 使用原离线口径。`rollout.json` 记录检查点哈希、物理终态、手部与非手部接触步数，以及首次手部接触时间、首次至末次手部接触之间的占比与最长中断。无手部接触时，三项时序指标为空。平面达标与物理接触分别核对，连续接触的正式阈值和独立评测初态集合仍待确认。

无需检查点的脚本正例和零动作负例回归，可在现有 LeKiwi 虚拟环境中运行 `scripts/check-lekiwi-rollout.py`。它还核对原脚本推物终态、轨迹回读和输出防覆盖。

人工遥操可通过 `scripts/start-lekiwi-trial.ps1` 和 `teleop --scene push` 使用相同初态。实际采集后先复核示范来源及本协议指标，再用约定的独立初态集合评测闭环。[人工试采入口](DEVELOPMENT.md#人工推物试采入口)

### 可选：比较固定时间窗内的手部接触

在上面的 `rollout` 命令末尾加 `--contact-window-steps 1 7722`，或给 Python 的 `rollout` / `rollout_checkpoint` 传 `contact_window_steps=(1, 7722)`。这只是覆盖默认回合（含接近阶段）的示例，不是正式考核区间。步号从场景初始化后的第 1 个物理步开始，包含两个端点。比较不同控制器时，在试验前统一步长和窗口，不随各自的首次或末次接触移动窗口。不传参数则不增加字段。

新增的 `rollout.json → physics.hand_contact_window` 与全程统计使用同一末端分类：夹爪计 `Fixed_Jaw`、`Moving_Jaw` 和 `Wrist_Pitch_Roll`，推板只计 `PushPlate`。`contact_fraction` 的分母是窗口总步数；`longest_gap_steps` 计入开头、内部和结尾所有连续无接触段的最大长度，`terminal_gap_steps` 只计窗口尾部连续无接触步数。乘以 `physics_timestep_s` 即得秒数。

`contact_loss_count` 统计窗口内相邻两步从有接触到无接触（`1→0`）的次数。连续脱离只计一次，末步刚脱离也计一次；跨窗口边界的变化不计。例：`1100110011` 与 `1100101011` 的接触占比均为 60%，最长中断均为 2 步，但分别脱离 2 次和 3 次。该计数不滤除单步抖动。`no_contact` 时计数为 0，须结合状态解读，不能当作持续接触；`unavailable` 时为 null。旧报告缺此字段时不能按 0 补齐。

| status | 含义 |
| --- | --- |
| contact_at_end | 末步有接触，不代表全程接触 |
| terminal_loss | 窗内曾有接触，末步已脱离 |
| no_contact | 完整观测但窗内从未接触，占比 0，两个间隔均为整个窗口 |
| unavailable | 未到窗口、窗口被截短或缺测，见 `unavailable_reason` 和 `observed_steps`；接触步数、占比与间隔均为 null |

例如前 3 步接触、后 7 步脱离，原首末接触区间的占比仍是 100%、最长中断为 0；固定 10 步窗口为 30%、末端脱离 7 步。比较时保留全部试验，单列不可用原因，不把缺测当成未接触或通过。该统计不改变原平面或物理推物判定，不从 NPZ 反推接触，不代表接触力、硬件实测或转弯成功。
