# LeKiwi 三末端模块化 · 第一阶段

保留原装夹爪和旧刚性推板，在相同工具接口上增加一个**轴向柔顺推板**。工具的物理定义与控制标定分开；这项验收只验证仿真与数据流程，不是实体设计定型或性能排名。

## 原生实验台：场景与末端

1. 在「采集」关闭单窗仿真，打开「场景与末端」。推物（80 mm 方块）可选原装夹爪、刚性推板、柔顺推板；夹持（30 mm 方块）只用原装夹爪。在同一面板的「初始位置」可管理当前场景、末端和规格可用的已存姿态。
2. 在「末端配置」调整板的宽、高、厚、质量与摩擦。展开可设置腕部安装偏移/转角，末端局部的接触面中心、TCP 及主惯量。接触面积是宽×高的名义面积，不是瞬时接触斑；未指定惯量按模型板尺寸质量推导。接触外法向随安装角变换。原装夹爪沿用上游碰撞几何和惯量，不把双爪冒充一个平面。
3. 点「应用配置」提交到本次实验台会话，下次打开仿真时才生效。运行或录制期间不能应用新配置；取消不改参数。应用不覆盖录像、已有起点或全局设置，不自动打开仿真。改规格后重新确认起点。网页 V28 不改界面和默认入口。

## 参数、坐标与数据身份

| 配置 | 碰撞和控制 | 默认值 |
| --- | --- | --- |
| 原装夹爪（claw） | 原上游两爪和开合执行器；保留历史几何基准、动作槽和卸力标定 | 上游物理定义；标称前伸量 320 mm |
| 刚性推板（plate） | 固定平面工作面，保留腕滚转，无开合执行器 | 90 × 50 × 8 mm、80 g、滑动摩擦系数 0.8；标称前伸量 340 mm |
| 柔顺推板（compliant） | 工作面沿外法向的反向被动压缩，弹簧和阻尼并联，无新增动作槽 | 初始名义几何/质量/摩擦同刚性板；400 N/m、6 N·s/m、10 mm 名义行程，非实体标定 |

[配置表](../extension/srtp_lekiwi/tool_profiles.json)将安装、碰撞工作面和主惯量、TCP、摩擦与柔顺参数和控制标定分别定义。固定推姿、标称前伸量和卸力属于控制，不等于几何测量值。增加同类平板规格只改配置；新增不同运动拓扑仍需模型构建逻辑。维护配置表时不要原位改写已用的内置工具身份；另建新 ID，或将实验调整保存在记录的配置覆盖项中。两个推板的第 6 路夹爪兼容槽保留为零，已有 15/9 时序接口不改。

统一 TCP 返回工具→世界、底盘或机械臂座的 4×4 变换。+X 沿工具外法向，+Y 为侧向，+Z 由叉积确定。夹爪仍在历史固定爪垫中心，推板锚定工作面中心，可加工具局部 TCP 偏移。柔顺 TCP 随滑块压缩，不是瞬时接触点。旧刚性档保留原锚计算。

原装夹爪和仅含原有宽、高、厚、质量、滑动摩擦变化的刚性板沿用旧标记；柔顺板和新增扩展配置写入完整配置身份及哈希。录制、起点、数据集、模型和三维回看按实际规格核对，不因名称相同而混用。闭环从检查点还原配置。夹爪专属渐进卸力和滤波不迁移到推板。

## 复跑三种末端

基线 6bfe518；云端 MuJoCo 3.3.6、LeKiwi 32cf6a6。按[环境说明](ENVIRONMENT.md)准备依赖，在仓库根目录使用 WSL Bash：

~~~bash
set -eu
repo="$(printenv LEKIWI_ROOT || printf '%s/projects/lekiwi' "$HOME")"
py="$repo/.venv/bin/python"
export PYTHONPATH="$PWD/extension:$repo/packages/lekiwi_sim:$repo/packages/lekiwi_teleoperate"
mkdir -p "$HOME/projects/srtp-lekiwi/runs"
out=$(mktemp -d "$HOME/projects/srtp-lekiwi/runs/tools-XXXXXXXX")
"$py" -B -m unittest discover -s extension/tests -p 'test_tool*.py' -v
"$py" -B scripts/check-lekiwi-tools.py --output "$out/check" --device cpu --tools claw plate compliant
~~~

每种录 3 段（各 234 帧），按回合划分训练和验证，分别导出/回读 LeRobot、回放第一段、训练 200 步、检查错误工具被拒绝，最后试跑各自模型。核对 summary.json 中各工具的 closed_loop.auto_stop.task_passed，再按[评价协议](EVALUATION.md)检查非预期接触；一次通过只说明流程可用。比较物理效果时锁定方块的世界初态和其他变量，不能把各末端的默认 TCP 相对初态当作相同世界初态。柔顺是单轴近似，MuJoCo 行程限制有求解容差，不是实体硬止挡。

## 原版保留与历史复现

### 复跑两种末端

在包含本阶段改动的项目根目录运行。原仓库基线为 `2f1b14d`，上游 LeKiwi 为 `32cf6a6`，MuJoCo 为 `3.3.6`。按[环境说明](ENVIRONMENT.md)准备 LeKiwi、Rerun、LeRobot 和 PyTorch；只跑控制检查不代表训练链通过。以下在 WSL Bash 中用新建目录运行，不复用实验台选集：

```bash
set -eu
repo="${LEKIWI_ROOT:-$HOME/projects/lekiwi}"
py="$repo/.venv/bin/python"
export PYTHONPATH="$PWD/extension:$repo/packages/lekiwi_sim:$repo/packages/lekiwi_teleoperate${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p "$HOME/projects/srtp-lekiwi/runs"
out=$(mktemp -d "$HOME/projects/srtp-lekiwi/runs/tools-XXXXXXXX")
echo "$out"
"$py" -B -m unittest discover -s extension/tests -p 'test_tools.py' -v
"$py" -B scripts/check-lekiwi-tools.py --output "$out/check" --device cpu
```

核对 `$out/check/summary.json` 下的 `claw`、`plate` 两项。每种末端各采 3 段脚本示范（40、45、50 mm/s），回放第 1 段，导出并回读 LeRobot，按整段分出验证集，训练 200 步。脚本还检查异种末端的权重是否被拒绝，再分别运行估算对位和自动停车。即使生成了报告，也要确认两项 `closed_loop.auto_stop.task_passed` 均为真。

单独试验几何参数时可用以下命令。示例沿用默认值（顺序为宽、高、厚，单位 mm；质量单位 g）：

```bash
"$py" -B -m srtp_lekiwi.cli push --output "$out/sample" \
  --tool plate --plate-mm 90 50 8 --plate-mass-g 80 --plate-friction 0.8
```

这只是脚本接触检查。离线评价看推进和横偏；闭环还要读 `rollout.json` 中的 `auto_stop.task_passed`、`physics.nonhand_robot_contact_steps` 和接触时间，不能用训练损失或一次回放替代。[评价协议](EVALUATION.md)另列阈值和停车标准。

## 夹爪基线和统一坐标

- **夹爪可复现。** 不指定工具的普通推物仍使用 `claw`。历史无工具标记的夹爪检查点沿用原接口；从检查点闭环时由权重恢复工具，不拿旧权重套推板。原机 164 段模型及哈希见[原始对照](../03_HISTORY.md#2026-12-16--164-段模型对照)，原机固定初态轨迹是 `compare164/new/fixed+0/trajectory.npz`。复现时用[固定初态命令](EVALUATION.md#固定初态-bc-闭环)换成该模型、指定新目录，保持默认自动停车、不加辅助；比对两份 NPZ 的 `states`、`actions` 形状与逐帧最大绝对差。
- **模型与控制分开。** [工具定义](../extension/srtp_lekiwi/tools.py)中的 `ToolSpec` 描述末端。推板默认 90 × 50 × 8 mm、80 g、滑动摩擦系数 0.8，在独立运行目录生成 MJCF，不改上游；保留腕滚转，移除两爪及开合执行器。连接杆只作显示，不另计碰撞，质量合入推板。固定推姿和标称前伸量属于控制标定 `PushCalibration`，不等于测量值。
- **工具中心点（TCP）。** `Simulation.tcp_pose(frame)` 返回 4 × 4 齐次矩阵，把工具坐标映射到世界 `world`、移动底盘 `base` 或机械臂座 `arm`。前三列为标称推向、侧向、两者叉积构成的右手坐标轴，末列前三项为位置（米）。夹爪原点取固定爪垫 `fixed_jaw_pad_1` 的几何中心以保持历史行为；推板取 `push_face` 中心沿法向外移半厚度，即工作面中心。TCP 不是瞬时碰撞点，也不是逆运动学解。

## 夹爪依赖清单

以下为双工具阶段历史盘点，按 LeKiwi 生产入口、兼容接口、回归夹具和历史探针盘点，省略 `extension/srtp_lekiwi/` 和 `scripts/` 前缀。兼容字段不代表推板还有开合自由度。仓内随附的 `codex-robotics-skills/skills/motion-planning/` 内也有夹爪识别和抓取坐标逻辑，但不被本阶段入口调用，不随推板改动。

| 入口 | 原依赖与处理 |
| --- | --- |
| `tools.py`、`simulation.py` | 原腕部安装位置 `Fixed_Jaw`、`Moving_Jaw`、`Jaw` 关节和执行器、爪垫几何由工具选择。保留 15 维状态、9 维动作；推板只驱动五个臂关节，第 6 槽 `arm_gripper.pos` 的实际命令和观测为零，底盘槽位不移。 |
| `pushing.py`、`rollout.py` | 推姿、置物参照、直接对位与接触分类取当前工具；`PUSH_POSE`、`HAND_BODIES` 保留旧夹爪值；`estimate_jaw_y` 名称为兼容，按所选工具估算 TCP。估算对位用标称前伸量，夹爪 320 mm、推板 340 mm；渐进卸力及依赖它的滤波不迁移到推板。 |
| `cli.py`、`bridge.py`、`teleoperation.py`、`live_session.py` | 桥接和键盘保留六关节接口。终端仅在夹爪模式提示 `P/;`；推板忽略开合命令。30 mm 夹持初始化依赖开爪，只允许夹爪。录制起点按场景、末端和关节签名校验；旧版起点仅夹爪可用。 |
| `desktop_source.py`、`desktop_desk.py`、`desktop_worker.py`、`desktop_stream.py`、`desktop_preview.py`、`desktop_capture.py` | `启动SRTP实验台.cmd` 与 `start-lekiwi-trial.ps1` 分别传递原生和独立试采的推物工具，采集端区分推物与夹持；预览图形里的 `base_plate_layer_2_link` 是底盘，不是新增推板。 |
| `desktop_gamepad.py`、`desktop_keymap.py`、`experiment-desk-live.js`、`experiment-desk.html`、`experiment-desk.py`、`live_view.py` | 手柄保留兼容通道；原生推板模式屏蔽开合键及扳机开合量，键位图提示无开合。网页保留原夹爪路径；Rerun 旧爪体名称仅用于绘制区分，不作为接触判据。 |
| `data.py`、`review_view.py`、`review_batch.py`、`experiment_desk_review.py`、`desktop_review.py`、`desktop_experiment.py`、`evaluation.py`、`learning.py` | 记录、单回合俯视回放、选集、评价与训练传递工具规格。回放展示已录状态，不等于重跑物理；动作和网络列名保留原夹爪槽。不得合并不同工具或不同推板规格。 |
| 历史测试 | `check-lekiwi-grasp.py` 直接检查双爪接触；`check-lekiwi-trial.py`、`check-lekiwi-rollout.py`、`test_rollout_stop.py` 保留原推姿和夹爪控制回归；`test_desktop_source.py` 的拆帧一致性用例固定夹爪姿态作为回归夹具；`check-experiment-desk-live.cjs` 的开合断言只针对原网页。双工具另用 [test_tools.py](../extension/tests/test_tools.py) 和[流程检查](../scripts/check-lekiwi-tools.py)。 |
| [历史姿态搜索](../work/push_search.py) | 直接读取 `fixed_jaw_pad_1`，按原夹爪姿态和前伸目标搜索，是旧夹爪探针，不在正式控制、采集或训练链上。保留原样，不用来校准推板。 |

## 再做失败区域补采前

1. **先固定起点口径。** 默认置物点是 TCP 的世界 X 加 130 mm，世界 Y 取 TCP 的 Y 加指定偏移。换末端后世界坐标会变。要比较同一任务，可固定世界初态并核对两种工具都无初始穿插；要比较同一接近间距，则固定 TCP 相对初态，另列世界初态。两类结果不能混报。
2. **分开标定和留出评测。** 先冻结推板尺寸、质量、摩擦及控制标定，再锁定评测集、种子、偏移、摩擦和扰动。旧夹爪失败点只作回归线索。推板需要自己的示范与检查点，不能用评测样本训练；未接触、推进不足、触发过晚和停后滑移分开统计。
3. **保持可追溯。** 新 NPZ 的 `srtp_tool_json` 标量与同名 JSON 的 `metadata.tool` 交叉核对，不要把该标量当成第六组时序数据。保留 NPZ 和同名 JSON、LeRobot 的 `meta/srtp_tool.json`、检查点及哈希。按[录制起点说明](../HANDOVER.md#保存并复用录制起点)分别录制。所有脚本测试限仿真，不代替前台真人操作或实体硬件验收。
