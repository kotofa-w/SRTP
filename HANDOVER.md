# SRTP 项目接手

更新日期：2026-12-02（Asia/Hong_Kong）

## 从这里接手

先读 [项目目标](01_PROJECT.md) 与 [当前状态](02_STATUS.md)。当前 Windows 实验台为版本 10。单窗采集、逐回合回看、审核与批量导出已有验收，GPU 训练有既有选集的验收记录。

1. 在 Windows 文件资源管理器双击 [启动SRTP实验台.cmd](scripts/启动SRTP实验台.cmd)。若旧版还在运行，先保存录制、关闭仿真并退出旧版。进入「采集」后使用画面旁固定的主操作位，红色停轮按钮独立。
2. 「键位图」展示键盘和 Xbox One。键盘用 WASD 平移、Q/E 转向，方向键或 Y/H 升降肩部，U/J 升降肘，I/K 升降腕。Xbox One 按住 LB 使能运动，十字键左右转向或旋腕，右杆在取控后直接操作固定中心视角。取控时拦截页面滚动，Esc 释放后恢复。连接、回中与机械臂模式详见 [手柄说明](docs/DEVELOPMENT.md#xbox-one-手柄)。
3. 「停止并保存」后可复位并录下一段，也可在最新回执标记、排除重录或直接进入回看。「结束采集并回看」会在确认并保存当前段后打开原先选中的回合。
4. 在「审核与导出」查看计数，导出全部保留回合或自定义选集。选集可直接进入训练和「实验与结果」。独立 WSLg 试采位于「高级操作」。详细操作见 [开发说明](docs/DEVELOPMENT.md#srtp-实验台)。

## 待验证与恢复入口

1. 先用实体 Xbox One 接入 Windows，确认 USB／蓝牙的标准映射、回中、右杆视角和拔出停轮，再做真人试采。
2. 若长时间混用键盘和手柄时出现无动作或超时，先保留当时页面提示与 `/api/live` 状态，再对照 `scripts/check-experiment-desk-live.cjs` 的 `SRTP_DESK_GAMEPAD=1` 分支。现有证据为长组合回归曾失效，单独键盘及手柄切回键盘的定向复测通过。[历史](03_HISTORY.md#2026-12-02--机械臂升降与取控滚动校正) · [验收](evidence/lekiwi/vertical-controls-20261202.json)
3. 如需复验导出或结果入口，优先检查现有 226 帧选集。策略闭环与示范质量安排在真人样本复核后。

## 运行与证据

- [界面改进方案](docs/EXPERIMENT_DESK_UI_PLAN.md)两阶段均已完成。采集会话 `live-2a0301446dad` 的第 1、3 段已导出为选集 `20261202-152634-ca34b7c1`，共 226 帧且回读一致。新选集可用于检查工作流，两段均为自动验收样本。[采集验收](evidence/lekiwi/experiment-desk-ui-20261202/acceptance.json) · [审核验收](evidence/lekiwi/experiment-desk-review-ui-20261202/acceptance.json)
- 环境为 Windows Python 3、WSL Ubuntu 24.04、MuJoCo 3.3.6、LeRobot 0.4.0 和 Rerun 0.26.2。上游与虚拟环境在 WSL 的 `~/projects/lekiwi`。项目扩展通过 `scripts/run-lekiwi.sh` 同步到 WSL；运行数据、模型和报告位于 `~/projects/srtp-lekiwi/runs/experiment-desk/`。
- 浏览器自动按键在同一个 MuJoCo 实例录完三段，验证了松键、失焦、断线和画面冻结保护。审核选集 `20261126-014834-1c65df52` 导出第 1、3 段，共 75 帧，复用该 LeRobot 数据完成 RTX 5060 的 200 步行为克隆。两条验收轨迹均未达到暂定推物条件。 [单窗验收](evidence/lekiwi/experiment-desk-live-20261126/acceptance.json) · [导出验收](evidence/lekiwi/experiment-desk-review-20261126/acceptance.json) · [训练验收](evidence/lekiwi/experiment-desk-review-20261126/training-acceptance.json)
- 本轮独立验收实例均已退出。私有 `main` 保存源码、操作说明、截图和小型验收记录。WSL 运行数据、模型及本地查看器缓存位于原机。异机接手先核对环境，使用同一选集时从原机迁移数据。[环境说明](docs/ENVIRONMENT.md)
- 策略闭环成功率、持续接触、一次转向任务、人工示范质量和实物验证尚无验收结论。开发记录见 [项目历史](03_HISTORY.md)，本机工作区导航见 [文件索引](04_FILE_INDEX.md)。

## 汉化专项历史交接

2026-11-18 的 MuJoCo 3.3.6 文档汉化计划内五个阶段已完成。阅读入口为 [中文概述](docs/mujoco_zh/00_OVERVIEW.md)，包含八章导航。交付与实测范围见 [当前状态](02_STATUS.md#汉化交付验收)，下方保留原任务范围和接手提示词。

---

## 一、汉化任务背景与基线

本项目当前运行与开发环境采用 **MuJoCo 3.3.6**（Google DeepMind 官方开源架构，基于 `import mujoco` 与 `MjSpec`）。

### 1. 现状与缺口分析
- **官方真源**：[mujoco.readthedocs.io](https://mujoco.readthedocs.io/)，全英文，内容覆盖物理原理、MJCF XML 参考、C API、原生 Python 绑定、`MjSpec` 及插件机制。
- **社区既有成果**：国内现有译本（如 `docs.mujoco.cn`、`tigerneil/mujoco-zh` 等）仅翻译了基础 Overview 与早期 XML 建模的部分概念，且多已停更。
- **严重断档部分**：
  1. **Python 绑定完整指南**（目前大多中文网帖仍停留在已废弃的第三方 `mujoco-py`，缺乏 DeepMind 官方 Python 绑定的系统性说明）；
  2. **`MjSpec` 程序化动态建模**（MuJoCo 3.2+ 里程碑新特性，国内译本完全空白）；
  3. **3.x 物理求解器与 XML 新特性**（`implicitfast` 积分器原理、`<plugin>` 动态扩展、`solref`/`solimp` 接触刚度调优）；
  4. **XML Reference 完整参考字典**（大量底层标签属性缺乏精准中文对照）；
  5. **Computation 计算原理与动力学推导**（高难度数学与物理实现部分缺乏严谨中文对照）。
- **已交付基础**：已在 [docs/MUJOCO_3_COMPLEMENTARY_ZH.md](docs/MUJOCO_3_COMPLEMENTARY_ZH.md) 中完成了 Python 绑定、`MjSpec` 和 3.x 求解器核心特性的翻译与整理。

### 2. 汉化产物存放路径规范
- 汉化产物统一存放在：`D:/Agent/Chatgpt/SRTP/docs/mujoco_zh/`
- 目录结构规划：
  ```text
  docs/mujoco_zh/
  ├── 00_OVERVIEW.md         # 概述、物理引擎理念与通用设计
  ├── 01_MODELING.md         # MJCF 建模指南（Body, Geom, Joint, Actuator 等）
  ├── 02_XML_REFERENCE.md    # MJCF XML 完整属性字典速查
  ├── 03_PYTHON_API.md       # 官方原生 Python 绑定指南与命名访问
  ├── 04_MJSPEC_GUIDE.md     # MjSpec 程序化动态建模完全手册
  ├── 05_COMPUTATION.md      # 物理计算、动力学方程与接触约束求解
  ├── 06_PROGRAMMING_C.md    # C/C++ 核心 API 与内存架构
  └── 07_PLUGINS.md          # 插件机制与扩展组件
  ```

---

## 二、汉化翻译原则与术语保留准则

1. **专业术语保留原则（严禁生硬直译）**：
   - 核心对象与类名保持英文：`MuJoCo`, `MjModel`, `MjData`, `MjSpec`, `MjVFS`, `mj_step`, `mj_forward` 等；
   - 状态量与变量名称保持英文：`qpos`（广义位置）, `qvel`（广义速度）, `qacc`（广义加速度）, `ctrl`（控制输入）, `sensordata`（传感器数据）, `xpos`（笛卡尔世界坐标）, `xquat`（世界四元数）等；
   - 物理/数学机制保持标准学术惯例：`implicitfast`, `Euler`, `Runge-Kutta`, `solref`, `solimp`, `condim`, `margin`, `friction` 等；
   - MJCF 标签与属性保持英文：`<worldbody>`, `<geom>`, `<joint>`, `<actuator>`, `<plugin>` 等。
2. **表述准确与信达雅**：
   - 叙述逻辑清晰、中文表达符合机器人工程与动力学学科习惯；
   - 数学公式采用标准 LaTeX 格式呈现；
   - 代码示例保持 100% 语法正确，添加清晰中文注释。

---

## 三、直接复制给 Codex 的开箱提示词 (Prompt for Codex)

如果需要在 Codex（CLI 或网页端 Agent）中快速启动并接手该汉化任务，请直接复制并发送以下完整提示词：

```markdown
你现在接手了 MuJoCo 3.3.6 官方文档的系统性中文汉化与本地化工程。

【项目根目录与环境】
1. 项目路径：D:/Agent/Chatgpt/SRTP
2. 目标版本：MuJoCo 3.3.6（Google DeepMind 官方开源新版）
3. 官方真源：https://mujoco.readthedocs.io/
4. 汉化输出目录：`docs/mujoco_zh/`（若不存在请创建）
5. 现有参考基础：
   - 既有初阶翻译：国内社区（如 docs.mujoco.cn）涵盖了部分 Overview 与 Modeling 基础；
   - 本地核心增补：已在 `docs/MUJOCO_3_COMPLEMENTARY_ZH.md` 中完成了官方 Python 绑定、MjSpec 动态建模及 3.x 求解器核心特性的翻译与提炼。

【核心翻译准则与规范】
1. 术语保留：严禁对核心标识符生硬直译！
   - 核心对象：`MuJoCo`, `MjModel`, `MjData`, `MjSpec`, `MjVFS`, `mj_step` 等保留英文；
   - 核心物理量与数组：`qpos`, `qvel`, `qacc`, `ctrl`, `sensordata`, `xpos`, `xquat` 等保留英文；
   - 求解器与标签：`implicitfast`, `solref`, `solimp`, `condim`, `<worldbody>`, `<geom>`, `<actuator>`, `<plugin>` 等保留英文。
2. 质量要求：
   - 准确再现官方文档技术内涵，行文流畅自然，符合中文动力学与机器人工程用语习惯；
   - 所有的代码示例、参数类型与默认值必须精确无误，代码内配合中文注释；
   - 公式一律使用标准 LaTeX 规范。
3. 过程与文件索引：
   - 遵循项目规则，新增或变动文件时同步更新 `04_FILE_INDEX.md`；
   - 阶段性成果记录于 `02_STATUS.md`。

【你的汉化执行计划与阶段任务】
请按以下结构化模块，分阶段完成汉化与输出：
- 阶段 1：构建 `docs/mujoco_zh/00_OVERVIEW.md` 与 `docs/mujoco_zh/01_MODELING.md`（概述、设计理念与 MJCF 树形建模规范）；
- 阶段 2：构建 `docs/mujoco_zh/02_XML_REFERENCE.md`（完整 MJCF XML 属性字典速查与释义）；
- 阶段 3：构建 `docs/mujoco_zh/03_PYTHON_API.md` 与 `docs/mujoco_zh/04_MJSPEC_GUIDE.md`（官方原生 Python 绑定、命名访问、Passive Viewer 及 MjSpec 动态建模实战）；
- 阶段 4：构建 `docs/mujoco_zh/05_COMPUTATION.md`（广义坐标动力学、接触约束求解器、凸优化摩擦锥与积分算法）；
- 阶段 5：构建 `docs/mujoco_zh/06_PROGRAMMING_C.md` 与 `docs/mujoco_zh/07_PLUGINS.md`（C/C++ 内存契约、动态插件扩展与布料/线缆仿真）。

【当前首个动作】
请首先读取 `02_STATUS.md`，以其中的交付状态和验证记录为准；阅读入口为 `docs/mujoco_zh/00_OVERVIEW.md`。当前五阶段已验收，具体补译或勘误以新请求为准。
```
