# SRTP 项目接手

更新日期：2026-12-13（Asia/Hong_Kong）

## 从这里接手

先确认[当前状态](02_STATUS.md)，再按下列步骤启动网页实验台。[私有 main](https://github.com/kotofa-w/SRTP/tree/main) · [功能总览](README.md) · [项目材料撰写说明](docs/DEVELOPMENT.md#项目材料撰写说明)

1. 在 Windows 文件资源管理器双击 [启动SRTP实验台.cmd](scripts/启动SRTP实验台.cmd)。若旧版仍在运行，先保存录制、关闭仿真并退出旧版。进入「采集」，用场景按钮选推物（80 毫米）或夹持（30 毫米），再开仿真，等待画面更新后取控。仿真空闲时切换会释放控制并复位场景。录制中或暂停时，先结束并保存本段。[按钮位置](evidence/lekiwi/v23-controls-20261212.png) · [操作说明](docs/DEVELOPMENT.md#srtp-实验台)
2. 在「键位图」查看键盘和 Xbox One 操作。模拟手柄已核对 LB 使能、松开 LB 后切回键盘、右杆固定视角及断连停轮。画面停止更新或比最近的发布状态落后超过 30 个仿真步时，页面撤控。仿真在线而预览连续 8 秒无新帧或明确报错时，可点「重连画面」。它保留仿真和当前录制，画面追上后手动取控。整页刷新仍可重连同一仿真。[手柄说明](docs/DEVELOPMENT.md#xbox-one-手柄) · [撤控与重连验收](evidence/lekiwi/live-preview-control-20261203.json)
3. 「暂停录制」冻结同一回合并释放控制，「继续录制」后需要手动取控。也可从暂停状态直接「结束并保存」。保存后可复位录下一段、排除重录或回看。「审核与导出」支持自定义选集。[暂停与保存](docs/DEVELOPMENT.md#srtp-实验台) · [审核与训练](docs/DEVELOPMENT.md#回看审核与训练)

## 下一步接手

[Windows 原生预览原型](docs/LEKIWI_NEXT_STEPS.md#复现原生预览) 仅供单独排查。先用 [离线命令](docs/LEKIWI_NEXT_STEPS.md#离线核对长帧与回执) 查看已有 JSON。需要后台验证时使用隐藏窗口，不抢占焦点；不要让两端同时持控。

## 已验证

要核对某个版本的证据，请查[历史验收清单](03_HISTORY.md#已验证)；能否作为日常入口以[当前状态](02_STATUS.md)为准。

## 待验证与恢复入口

按遇到的问题选择，不必按顺序重做旧验收。

1. **偶发撤控**：先保留页面提示、两端帧号、Rerun 回收日志与浏览器、Windows、WSL 的同请求标记。[V15 短回归](evidence/lekiwi/v15-preview-isolation-20261208.json) · [V15 正式限额验收](evidence/lekiwi/v15-600mb-viewer-gc-20261208.json)
2. **真人试采**：先做键盘短回合，依次核对底盘点动、夹爪对位、松键停轮、保存和回读。有实体 Xbox One 时分开记录 USB／蓝牙映射、回中及拔出停轮。无动作或卡顿时保留页面提示、`/api/live` 的发布帧与页面已见帧，并参照现有测试入口。[开发验收入口](docs/DEVELOPMENT.md#srtp-实验台)
3. **复查闭环**：先核对数据来源和检查点。702 帧脚本检查点用于固定初态 `rollout`，226 帧选集用于复查训练结果页，不能互换。[闭环入口](docs/EVALUATION.md#固定初态-bc-闭环) · [结果](evidence/lekiwi/straight-push-rollout-20261208.json) · [偏移对照入口](docs/STRAIGHT_PUSH_PILOT.md)

## 运行与数据

- 环境为 Windows Python 3、WSL Ubuntu 24.04、MuJoCo 3.3.6 和 LeRobot 0.4.0。WSL 上游与虚拟环境位于 `~/projects/lekiwi`，项目扩展通过 `scripts/run-lekiwi.sh` 同步。配置步骤见 [环境说明](docs/ENVIRONMENT.md)。
- 私有 `main` 备份源码、说明和小型验收证据。运行轨迹、选集、模型及报告位于原机 WSL 的 `~/projects/srtp-lekiwi/runs/experiment-desk/`。本地专用探针、完整日志与网页资源缓存位于 `work/experiment-desk-runtime/`。异机复用现有选集需要从原机迁移对应数据。 [项目历史](03_HISTORY.md) · [文件索引](04_FILE_INDEX.md)

## 汉化专项历史交接

查阅 [MuJoCo 3.3.6 中文手册](docs/mujoco_zh/00_OVERVIEW.md)、[交付验收](03_HISTORY.md#汉化交付验收)或[原专项范围及提示词](03_HISTORY.md#汉化专项历史交接)。该专项已结束，不是本次启动步骤。
