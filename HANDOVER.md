# SRTP 项目接手

更新日期：2026-12-16（Asia/Hong_Kong）

## 从这里接手

先确认[当前状态](02_STATUS.md)，再按下列步骤启动 Windows 原生实验台。[公开 main](https://github.com/kotofa-w/SRTP/tree/main) · [功能总览](README.md) · [图解快速上手](docs/QUICKSTART_ZH.md) · [项目材料撰写说明](docs/DEVELOPMENT.md#项目材料撰写说明)

1. 双击 [启动SRTP实验台.cmd](scripts/启动SRTP实验台.cmd) 或原快捷方式。默认推物 80 mm，标题旁可切换夹持 30 mm。点击「打开单窗仿真」。首次部署见[环境与入口](docs/DEVELOPMENT.md#srtp-实验台)。
2. 从右侧「键位图」查看键盘和 Xbox One 映射。中键环绕、滚轮缩放、Home 复位视角。Xbox 手柄松开 LB 后回中再按住 LB 使能，RB 切机械臂，X 微调，B 撤控。画面中断、失焦或暂停后手动重新取控。
3. 「结束并保存」后可复位录下一段。结束整批后先关闭仿真，切到「审核与导出」，点回合右侧「回看」，逐行标记，再点「导出全部保留」或进入「自定义选集」。在「全部导出记录」点「评价并训练」或「查看实验记录」。左侧「实验与结果」支持单独评价、沿用参数和查看产物。保存出错时保留窗口并重试。
4. 备用 [启动SRTP网页版.cmd](scripts/启动SRTP网页版.cmd) 仍提供 V28，详见[网页说明](docs/DEVELOPMENT.md#网页版-v28)。两端共用实验目录和本地端口，切换前在当前端退出实验台。仅关闭浏览器标签会保留网页服务。

## 切换推物末端

在含本阶段改动的项目根目录打开 PowerShell，退出正在运行的实验台后执行：

```powershell
.\scripts\启动SRTP实验台.cmd --push-tool plate
```

选择推物 80 mm 时使用推板；切到夹持 30 mm 时只用夹爪，切回推物恢复启动时的选择。要换回夹爪，退出并双击原启动脚本，或指定 `--push-tool claw`。网页入口沿用夹爪。独立试采脚本可用 `-Tool plate`；非默认尺寸用[命令行复现说明](docs/END_EFFECTORS.md)。按工具分别录制、导出和训练，不在同一选集内混用。

## 保存并复用录制起点

1. 原生端打开仿真，先不录制。取得控制，调好底盘、机械臂、末端和方块，松键等姿态稳定，点右侧「保存起点」。系统撤控并保存，自动选中新起点和默认时间名称。可直接输入名称（最多 32 个字符），点击别处或按 Enter 确认，留空使用保存时间。按 Esc 取消本次改名，起点仍保留。展开列表，悬停查看保存时间和场景，右键选择「重命名」可原位修改，不改变姿态和轨迹关联。
2. 「回到起点」可预览。点「从起点录制并控制」或「从起点录下一段」，系统会在写入第一帧前重新恢复所选姿态并清零速度。「排除并重录」也使用所选起点。为避免无意改变起点，录制和暂停期间不能保存或切换起点。
3. 「从当前位置续录」忽略起点。选择「不套用起点」可恢复原先的录制和默认复位行为。重开仿真后请在下拉框按名称或保存时间重新选择，推物和夹持分别保存。只恢复仿真姿态，不恢复镜头或按键。
4. 起点保存在 WSL 的 `~/projects/srtp-lekiwi/runs/experiment-desk/recording-starts/`。夹爪起点分 `push/`、`grasp/`，推板用 `push/plate/`。每次保存新增一份。采用起点的轨迹在同名 JSON 的 `metadata.recording_start_id` 记录来源。迁移数据时一并复制该目录。

## 直线推物首批采集

以下 164 段模型及卸力、滤波参数仅适用于夹爪。推板需用同规格数据另训。

测试[自适应位移滤波](docs/EVALUATION.md#自适应位移滤波)时，在估算对位和卸力开关后追加 `--filtered-stop`。标准无噪声回合通常显示 `filter_active=false`。注入观测噪声与延迟需使用实验记录中的 WSL 脚本。

复测停车卸力时用 `--estimated-alignment --unload-stop`，仅去掉 `--unload-stop` 即为对照组。两次使用不同的新输出目录。[参数与扰动测试](docs/EVALUATION.md#停车后渐进卸力)

测试初始偏航纠正时，使用下方候选权重和独立输出目录。读取仿真爪垫位置用 [`--alignment-assist`](docs/EVALUATION.md#偏航与爪端对位辅助)，用底盘位姿估算爪端位置选 [`--estimated-alignment`](docs/EVALUATION.md#固定臂姿下估算爪端位置)。两者与 `--forward-assist` 三选一。命令行开关只改变控制，组合扰动初态需按实验记录中的 WSL 脚本设置。

164 段候选权重在 WSL 的 `~/projects/srtp-lekiwi/runs/failure-fill-20261216/compare164/bc/bc_model.pt`。按[闭环入口](docs/EVALUATION.md#固定初态-bc-闭环)替换检查点和输出目录。测试[对正后辅助前进](docs/EVALUATION.md#对正后辅助前进)时追加 `--forward-assist`，对照组省略此项，分别使用新目录。

已有仿真对照可在「实验与结果」查找「多初态推物 · 模拟 44 + 40 段」。该选集含脚本示范，单独用于模拟实验。实验记录目录下的 `autonomous/summary.json` 汇总闭环测试，子目录保存逐次轨迹。新模型推理请使用当前项目的 `rollout_checkpoint`，由检查点选择特征变换。

1. 进入「采集」，选「推物 80 mm」并打开仿真。先点「取得控制」练习，W/S 前后、A/D 横移、Q/E 转向。接近时按住 Shift 降到约三分之一速。松键停止，空格或 Esc 撤控。
2. 「仅复位」后先试录一段，检查暂停、继续后重新取控、保存回执和回放。将操作测试标为「排除」。正式采集前确定本地备份位置并验证恢复，预先划定独立评价条件。[试验设计](docs/STRAIGHT_PUSH_PILOT.md)
3. 每段从复位静止开始，点「开始录制并控制」。先对正方块中心，再减速接近，让手部平稳接触并沿世界 +X 推进。松键停稳，点「结束并保存」，确认帧数与时长合理。下一段用「复位并录下一段」，每段只做一次任务。
4. 建议先录 3–5 段，逐条回看。直线试验暂按前进至少 50 mm、全程最大绝对横偏不超过 20 mm、有手部接触、无初始重叠和非手部碰撞筛查。数值与物理下限需另核对[评价指标](docs/EVALUATION.md)，看不准就留「待审核」。
5. 在「审核与导出」仅将合格示范标为「保留」。误操作、画面中断和失败段标为「排除」并另记原因。独立评价单独记录，不加入训练选集。按完整回合划分训练和验证，夹持与推物分开。首批通过后再扩展对位、纠偏、减速和接触恢复等情形。

## 下一步接手

[Windows 原生预览原型](docs/LEKIWI_NEXT_STEPS.md#复现原生预览) 仅供单独排查。先用 [离线命令](docs/LEKIWI_NEXT_STEPS.md#离线核对长帧与回执) 查看已有 JSON。需要后台验证时使用隐藏窗口，不抢占焦点；不要让两端同时持控。

## 已验证

要核对某个版本的证据，请查[历史验收清单](03_HISTORY.md#已验证)；能否作为日常入口以[当前状态](02_STATUS.md)为准。

## 待验证与恢复入口

按遇到的问题选择，不必按顺序重做旧验收。

1. **偶发撤控**：先保留页面提示、两端帧号、Rerun 回收日志与浏览器、Windows、WSL 的同请求标记。[V15 短回归](evidence/lekiwi/v15-preview-isolation-20261208.json) · [V15 正式限额验收](evidence/lekiwi/v15-600mb-viewer-gc-20261208.json)
2. **真人试采**：先做键盘短回合，依次核对底盘点动、夹爪对位、松键停轮、保存和回读。有实体 Xbox One 时分开记录 USB／蓝牙映射、回中及拔出停轮。无动作或卡顿时保留页面提示、`/api/live` 的发布帧与页面已见帧，并参照现有测试入口。[开发验收入口](docs/DEVELOPMENT.md#srtp-实验台)
3. **复查闭环**：旧 702 帧脚本检查点与 226 帧选集已清除。使用新选集训练后，将示例中的旧路径替换为新检查点路径。[闭环入口](docs/EVALUATION.md#固定初态-bc-闭环) · [结果](evidence/lekiwi/straight-push-rollout-20261208.json) · [偏移对照入口](docs/STRAIGHT_PUSH_PILOT.md)

## 运行与数据

- 环境为 Windows Python 3、WSL Ubuntu 24.04、MuJoCo 3.3.6 和 LeRobot 0.4.0。WSL 上游与虚拟环境位于 `~/projects/lekiwi`，项目扩展通过 `scripts/run-lekiwi.sh` 同步。配置步骤见 [环境说明](docs/ENVIRONMENT.md)。
- 公开 `main` 备份源码、说明和小型验收证据。运行轨迹、选集、模型及报告位于原机 WSL 的 `~/projects/srtp-lekiwi/runs/experiment-desk/`。本地专用探针、完整日志与网页资源缓存位于 `work/experiment-desk-runtime/`。异机复用现有选集需要从原机迁移对应数据。 [项目历史](03_HISTORY.md) · [文件索引](04_FILE_INDEX.md)

## 汉化专项历史交接

查阅 [MuJoCo 3.3.6 中文手册](docs/mujoco_zh/00_OVERVIEW.md)、[交付验收](03_HISTORY.md#汉化交付验收)或[原专项范围及提示词](03_HISTORY.md#汉化专项历史交接)。该专项已结束，不是本次启动步骤。
