# 视觉影子链路：采样预算与时序验收

之前的[实际影子试验](VISION_CONTACT_SHADOW.md)说明“每张图能识别”不等于“每一刻都有新鲜状态”。这轮针对云端的离屏计算瓶颈优化：只增加一个可选的观察程序，**不向控制器、实验台或实体设备发动作**。

## 优化与冻结

- 使用完整 560×420 RGB，不以仿真方块真值、当前 TCP 或任何位置预测选取感兴趣区。ArUco 方块中心与方向仍来自图像，TCP 来自同一次仿真采样、只参与接触间隙。方块真值只用于事后评分。当前候选为已知平地 T5 采用和原Tracker平面分支一致的直接平面解，不据此测离地或显著翘起的物体；原倾角分支和缺省应用不改。对侧虚拟相机、遮挡窗口及两次有效观测确认策略不变。
- 针对云机的软件 EGL，在**独立成像副本**中修改 [MuJoCo 的离屏多重采样](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#visual-quality)。不修改物理场景、默认渲染。运行时单独创建新进程，再设置 Mesa 的线程上限和 1 个消费者、4 个渲染逻辑 CPU 的分离亲和性；至少需要 5 个可用逻辑 CPU。这些设置不影响主程序。一次独立渲染先导已显示关闭离屏多重采样可能降低读回成本；它不证明在线时序达标，因此只用来选择实际先导变体。
- 在 seed 31 比较：初版 10 Hz 正多重采样大量出现尚不可用或到期；640 无多重采样提高可用率却未达到 80%、断触近邻的固定 1 mm 判别召回不足。480/0 初步时序也不稳定且可用图片位姿 P95 超限。因此先转为 6 Hz，再只做 7.5 Hz 的节奏变化，消费者一直为 30 Hz。6 Hz 的 167 ms 与 7.5 Hz 的 133 ms 采样间隔须和工作线程排队、成像和消费者等待一起看；年龄上限一直为 300 ms。P95 不是实时保证。
- 审核先导的全分辨率无多重采样原帧记录后，从预设 1.00/1.15/1.30/1.50/1.80 mm 网格选**第一个**满足两类召回的候选间隙；保留同帧 1 mm 消融。先固定最终档位、几何阈值和所有门槛，再运行另一组种子的匹配默认基线与候选。较小的几何修订仅用于这个可选实验；不会覆盖上一阶段已经冻结的 1 mm 基线。

## 预先定义的通过条件

两组新 seed 71、83 分别验收而非合并平均后判断。要求：和无影子脚本比 6 组物理数组逐字节相同；结果可用时刻不得晚于消费时刻，已知输出不得持有超过 300 ms 的源帧；稳态清晰窗口每组已知 tick ≥80%；晚超过一个 30 Hz 周期的消费者 tick ≤10%；遮挡后 300 ms 内未知且不能在原遮挡区间内凭遮挡结果重新变为已知；无遮挡可用帧上的位姿 P95 ≤2.5 mm/2°，实际接受图片的承力、非承力两类召回各 ≥85%，平衡准确率 ≥90%。质量另在同一轨迹每 12 个控制帧对应的实际无遮挡原图上比较：每法至少识别 95%，成对交集的位姿 P95 劣化不超过 1.0 mm/1.5°。

稳态清晰窗口是在 30 Hz 采样时钟上按仿真时间 1.0–18.4 秒，扣除预告的三段挡片和各自结束后 0.4 秒；同时报告完整回合的 568 tick 和实际取样全分母。从源帧到结果可取、到消费者的年龄和超期用真实单调墙钟计算，不能把仿真时间差当成计算耗时。掩码对应的是在渲染中实际遮住方向码的一角和部分码片，不是丢掉已经知道的位姿来模拟遮挡。

## 结果：云端不通过，WSL2 的限定影子观察通过

冻结候选：**7.5 Hz / 560×420 / 关离屏多重采样 / 仅平面估计 / 1 个协调线程CPU与 4 个渲染逻辑CPU**。与同频 640×480 原成像比较，消费者保持 30 Hz，源帧年龄上限 300 ms，恢复和翻转仍各需两帧，沿用固定 1.0 mm 接触阈值。

云端 EGL 的 seed 31 稳态清晰已知由同频参考 70/418 改为 265/418（63.4%），低于预先定义的 80%，**未开启云端留出集**。捕获到可取 P95 为 316.1→234.8 ms，候选渲染读回阶段 P95 150.0 ms。硬件瓶颈未进一步定位，不归因到显存、内存带宽或单独驱动调用。

实际通过的限定环境：Ubuntu 24.04 WSL2，EGL/Mesa 25.2.8 llvmpipe（LLVM 20.1.2），**CPU 软件渲染**，MuJoCo 3.3.6，OpenCV 4.11.0。先导 seed31 冻结后，**seed 71、83 各自**通过所有门槛。该 WSL2 环境的同频参考也通过两组独立留出的全部项目，因此优化是可选的延迟与精度权衡，不是达到本机基本可用性的必需步骤。不改默认参数，不把数字外推到别的主机、Windows 原生环境、GPU、相机或物理机器人。

| Seed / 严格同频工况 | 稳态已知 | 全回合已知 | 超期 | 取样到结果中位 / P95 (ms) | 最老已用源 (ms) | 位姿P95 (mm / °) | 承力 / 非承力召回 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 31 / 同频参考 | 410/418 | 475/568 | 0/568 | 47.2 / 55.2 | 66.7 | 0.98 / 0.60 | 100.0%/95.7% |
| 31 / 优化候选 | 404/418 | 463/568 | 0/568 | 28.4 / 31.2 | 33.8 | 1.23 / 1.04 | 97.1%/95.7% |
| 71 / 同频参考 | 410/418 | 475/568 | 0/568 | 46.6 / 54.1 | 66.7 | 0.96 / 0.56 | 100.0%/100.0% |
| 71 / 优化候选 | 394/418 | 455/568 | 0/568 | 28.7 / 31.1 | 33.4 | 1.23 / 1.01 | 95.1%/100.0% |
| 83 / 同频参考 | 410/418 | 475/568 | 0/568 | 46.6 / 54.5 | 66.7 | 0.96 / 0.63 | 100.0%/91.3% |
| 83 / 优化候选 | 394/418 | 459/568 | 0/568 | 28.4 / 30.5 | 66.7 | 1.17 / 0.92 | 96.1%/91.3% |

两种成像方法共享同一预告遮挡与图像对照定义，成对位姿误差不使用实际线程掉帧筛选；三次遮挡转未知分别验证。两物理工况的六个记录数组均和无观察器脚本逐字节相同。已知结果从真实单调时刻可用后才消费，不回填，也不声称恢复遮挡内不可见的接触转变。原始、归档、待复核与正式发布相区分。代码、门槛和两个独立主机结果可在[精简证据](../evidence/lekiwi/vision-shadow-qualification-20261217.json)核对。完整原始逐帧和图像未打包；只附[重算阈值所需的少量输入与清单](../evidence/public-research/README.md)。

## 复跑

使用 [从零安装说明](INSTALL.md) 的 LeKiwi 仿真 Python 环境与 EGL OpenCV，确认没有并行渲染负载。需要 6 Hz、640×480、关离屏多重采样、Mesa 四线程上限、seed 31 的 `scheduled-jobs.jsonl`、`qualified.json` 和 `simulation/telemetry.npz`。可直接使用[留存的可公开标定输入](../evidence/public-research/vision/margin-calibration-input)；也可以在自己的环境按同协议生成，不把公开结果表当作校准输入。文件夹应只作为输入，输出目录另建。没有输入文件时，可以先按下方命令重建标定。

```bash
py="${LEKIWI_ROOT:-$HOME/projects/lekiwi}/.venv/bin/python"
out="$(mktemp -d)"
pilot_source=evidence/public-research/vision/margin-calibration-input
export MUJOCO_GL=egl PYTHONPATH=extension OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
"$py" -m srtp_lekiwi.vision_shadow_optimization pilot --calibration-run "$pilot_source" --output "$out/pilot"
if "$py" -c 'import json,sys; sys.exit(json.load(open(sys.argv[1]))["selected"] is None)' "$out/pilot/freeze.json"; then
  "$py" -m srtp_lekiwi.vision_shadow_optimization holdout --freeze "$out/pilot/freeze.json" --output "$out/heldout"
else
  printf '%s\n' '本机先导未通过，不运行留出。'
fi
"$py" -m unittest discover -s extension/tests -p test_vision_shadow_optimization.py -v
```

只有同一主机上先导符合门槛才可继续；冻结参数和先导报告散列。若用 OSMesa 需显式设置 MUJOCO_GL=osmesa，读数单列，不替代云机 EGL。完整内部报告不作为公开安装依赖；复跑会在所选目录写出本次流水、成像样例和物理对照。受主机调度、软件驱动和 CPU 资源影响，复跑耗时不会逐字节重复，更不代表真实相机、WSL 前台或闭环硬实时。


### 没有标定输入时，从公开源码生成

这一步只生成旧口径的 **6 Hz** 标定输入。它不改仓库文件或后续 **7.5 Hz** 先导的默认参数。输出在首次创建的目录；依赖和工作目录同上。

```bash
py="${LEKIWI_ROOT:-$HOME/projects/lekiwi}/.venv/bin/python"
calibration_root="$(mktemp -d)"
MUJOCO_GL=egl PYTHONPATH=extension LP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  "$py" -B - "$calibration_root" <<'PYTHON'
from pathlib import Path
import sys
from srtp_lekiwi import vision_shadow_optimization as v

out = Path(sys.argv[1])
v.RATE_HZ = 6
v.reference_episode(out / "without-observer", v.PILOT)
v.run_one(out / "calibration", out / "without-observer", v.PILOT, "full-no-msaa-4", 1.0)
PYTHON
printf '%s\n' "$calibration_root/calibration"
```

将最后显示的目录作为上方的标定输入；该路径里的时序观测依本机负载变化。重新生成标定与在该主机重新通过 7.5 Hz 时序门槛是两个不同的验证。若先导未冻结可用配置，不启动留出测试。
