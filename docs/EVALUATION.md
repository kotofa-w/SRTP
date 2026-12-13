# 直线推物基线协议

日期：2026-11-17。协议标识：`straight-push-world-x-v1`。

本协议用于已有单方块场景的离线运动学评估，给后续人工示范和闭环控制提供统一入口。当前默认数值为工程基线，尚未确认成正式研究验收标准；转弯、连续接触控制和泛化实验另行定义。 横向扰动的操作入口见[直线推物小规模对照](STRAIGHT_PUSH_PILOT.md)。

## 任务与判定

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
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh evaluate --dataset /home/kotofa/projects/srtp-lekiwi/runs/scripted-collection/demonstrations.npz --output /home/kotofa/projects/srtp-lekiwi/runs/evaluation-new --target-distance 0.05 --lateral-tolerance 0.02
```

报告写入 `--output/evaluation.json`，保留输入绝对路径、SHA-256、参数、数据来源和逐 episode 指标；输出存在时报错。不会启动仿真、训练或网络上传。

最小回归检查使用现有 WSL 环境，覆盖直线、偏离后回归、回退、时间异常、非有限值、维度错误、episode 交错及防覆盖：

```bat
wsl.exe -d Ubuntu-24.04 --exec /home/kotofa/projects/lekiwi/.venv/bin/python /mnt/d/Agent/Chatgpt/SRTP/scripts/check-lekiwi-evaluation.py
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

先核对 `dataset_sha256` 与数据来源，再核对训练和验证的回合编号及帧数。既有训练用回合 0、1 的 468 帧，回合 2 的 234 帧仅用于验证。分回合留出并不保证初态不同。

- `episode_starts` 列出每回合首个采样状态；`train_object_y.initial_range_mm` 和 `distinct_initial_values` 只看训练回合首帧的世界坐标 Y，按 float32 精确值去重，不代表独立场景数。
- `frame_std_mm` 则用所有训练帧（不含验证帧）计算总体标准差。照 `learning.train` 的规则，归一化分母至少 0.001 mm。`normalized_delta` 是给定横移量除以该分母，表示输入变化量，不是初态相对均值的偏差，更不是成功概率。NumPy 对 float32 输入用 float64 累加，和 PyTorch 检查点可能有微小差异。

可用同一 Python 运行 `-B scripts/check-lekiwi-evaluation.py`。合成例中训练初始 Y 相同，逐帧标准差仍为 0.05 mm，横移 10 mm 使归一化输入改变约 200。此例只检查统计口径，不是实测结果。

## 固定初态 BC 闭环

`rollout` 使用现有训练检查点，在无界面的 MuJoCo 实例中从共享推物初态启动。每个控制周期读取刚生成的仿真状态，用训练时保存的归一化参数做 CPU 推理，并经现有动作限幅推进物理。指定尚不存在的输出目录：

```bash
bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh rollout \
  --checkpoint ~/projects/srtp-lekiwi/runs/training-verified/bc/bc_model.pt \
  --output ~/projects/srtp-lekiwi/runs/rollout-new
```

默认执行 234 个控制周期，每周期 33 个 1 ms 物理步。`trajectory.npz` 保留采样状态和实际限幅后的命令，`evaluation.json` 使用原离线口径。`rollout.json` 记录检查点哈希、物理终态、手部与非手部接触步数，以及首次手部接触时间、首次至末次手部接触之间的占比与最长中断。无手部接触时，三项时序指标为空。平面达标与物理接触分别核对，连续接触的正式阈值和独立评测初态集合仍待确认。

无需检查点的脚本正例和零动作负例回归，可在现有 LeKiwi 虚拟环境中运行 `scripts/check-lekiwi-rollout.py`。它还核对原脚本推物终态、轨迹回读和输出防覆盖。

人工遥操可通过 `scripts/start-lekiwi-trial.ps1` 和 `teleop --scene push` 使用相同初态。实际采集后先复核示范来源及本协议指标，再用约定的独立初态集合评测闭环。[人工试采入口](DEVELOPMENT.md#人工推物试采入口)

### 可选：比较固定时间窗内的手部接触

在上面的 `rollout` 命令末尾加 `--contact-window-steps 1 7722`，或给 Python 的 `rollout` / `rollout_checkpoint` 传 `contact_window_steps=(1, 7722)`。这只是覆盖默认回合（含接近阶段）的示例，不是正式考核区间。步号从场景初始化后的第 1 个物理步开始，包含两个端点。比较不同控制器时，在试验前统一步长和窗口，不随各自的首次或末次接触移动窗口。不传参数则不增加字段。

新增的 `rollout.json → physics.hand_contact_window` 使用原有手部碰撞体分类（两爪及腕部）。`contact_fraction` 的分母是窗口总步数；`longest_gap_steps` 计入开头、内部和结尾所有连续无接触段的最大长度，`terminal_gap_steps` 只计窗口尾部连续无接触步数。乘以 `physics_timestep_s` 即得秒数。

`contact_loss_count` 统计窗口内相邻两步从有接触到无接触（`1→0`）的次数。连续脱离只计一次，末步刚脱离也计一次；跨窗口边界的变化不计。例：`1100110011` 与 `1100101011` 的接触占比均为 60%，最长中断均为 2 步，但分别脱离 2 次和 3 次。该计数不滤除单步抖动。`no_contact` 时计数为 0，须结合状态解读，不能当作持续接触；`unavailable` 时为 null。旧报告缺此字段时不能按 0 补齐。

| status | 含义 |
| --- | --- |
| contact_at_end | 末步有接触，不代表全程接触 |
| terminal_loss | 窗内曾有接触，末步已脱离 |
| no_contact | 完整观测但窗内从未接触，占比 0，两个间隔均为整个窗口 |
| unavailable | 未到窗口、窗口被截短或缺测，见 `unavailable_reason` 和 `observed_steps`；接触步数、占比与间隔均为 null |

例如前 3 步接触、后 7 步脱离，原首末接触区间的占比仍是 100%、最长中断为 0；固定 10 步窗口为 30%、末端脱离 7 步。比较时保留全部试验，单列不可用原因，不把缺测当成未接触或通过。该统计不改变原平面或物理推物判定，不从 NPZ 反推接触，不代表接触力、硬件实测或转弯成功。
