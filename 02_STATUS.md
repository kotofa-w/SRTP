# 当前状态

2026-12-13（Asia/Hong_Kong）｜核对基线：`codex/desktop-preview` 本地提交 `1e1948f`。原生性能数字来自 `2921e2b` 阶段的留存报告，并非对后来改动的复测。

**日常采集仍用 V28 网页实验台。** Windows 原生预览已实现，但两组长测都出现超过 100 ms 的停顿，不能替代网页入口。[启动与恢复](HANDOVER.md#从这里接手) · [项目范围](01_PROJECT.md) · [文件索引](04_FILE_INDEX.md)

## 已验证的范围

- **网页采集。** [V28](evidence/lekiwi/v28-preview.json) 控制与录制为 30 Hz，隔离 Edge＋WSL 的时间线约更新 30 次/秒。已验证[推物 80 mm／夹持 30 mm 场景切换](evidence/lekiwi/v22-scene-switch-20261211.json)、[暂停及保存重试](evidence/lekiwi/v16-pause-save-20261208.json)、[键盘及模拟手柄](evidence/lekiwi/v23-controls-20261212.json)。这些记录不能代替真人或实体手柄验收。
- **原生预览。** 隐藏窗口统计不同姿态的成功交换，三轮均接近 60 次/秒；[本地](evidence/lekiwi/desktop-local-swap-1213.json)最长 307.126 ms，[实时](evidence/lekiwi/desktop-live-swap-1213.json)最长 213.423 ms。长帧内渲染调用耗时突出，根因未定。两种前端均未测显示器实显。
- **仿真推物。** [702 帧脚本数据训练的行为克隆策略](evidence/lekiwi/straight-push-rollout-20261208.json)在固定初态前进 8.854 cm，最大横偏 0.191 mm。方块初始横移 −10 mm 时未接触，+10 mm 时横偏超限。[另一个 226 帧选集](evidence/lekiwi/experiment-desk-training-20261203.json)只验证训练流程，两段均未达到暂定平面条件。
- **本地代码。** 已有[按回合区分导出任务](scripts/check-lekiwi-export-tasks.py)、[固定窗口接触统计](docs/EVALUATION.md#可选比较固定时间窗内的手部接触)和[长帧离线核对](scripts/desktop_stalls.py)入口。代码已纳入上述基线，不等于现有数据已重导出或重新验收。

本轮补丁补齐导出防覆盖、跨轮长帧复核、固定窗口脱离次数，并提供横向偏移和训练输入覆盖的检查入口。云端已验证离线逻辑；尚无新实机跑分、真人示范或策略训练结果。

## 下一步与限制

- 采集先做[真人短回合与保存回读](HANDOVER.md#待验证与恢复入口)。实体 Xbox 的 USB／蓝牙、持续操控和硬件推物均未验收。连续接触、一次转向与跨初态成功率仍不能从固定初态推断。[评价口径](docs/EVALUATION.md)
- 科研复核先按[直线推物小规模对照](docs/STRAIGHT_PUSH_PILOT.md)重跑原检查点的 −10、0、+10 mm，随后锁定独立评测初态。
- 排查原生长帧先[核对旧报告](docs/LEKIWI_NEXT_STEPS.md#离线核对长帧与回执)，再按需对齐同一次渲染的 CPU 采样与驱动事件。保留阴影、关闭反射，不放宽 250 ms 保护。

## 历史入口

[全部旧状态与原始证据链接](03_HISTORY.md#旧状态存档) · [过程与失败记录](03_HISTORY.md)。旧链接找不到小节时，在存档中按原题名查找。

<a name="2026-12-12-v24-审核与导出全站深色主题"></a>[V24 审核与导出](03_HISTORY.md#2026-12-12-v24-审核与导出全站深色主题) ·
<a name="2026-12-04-机械臂预览描边"></a>[机械臂预览描边](03_HISTORY.md#2026-12-04-机械臂预览描边) ·
<a name="2026-12-03-挂机断点"></a>[挂机断点](03_HISTORY.md#2026-12-03-挂机断点) ·
<a name="汉化交付验收"></a>[汉化交付验收](03_HISTORY.md#汉化交付验收)
