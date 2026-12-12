# SRTP 项目接手

更新日期：2026-12-12（Asia/Hong_Kong）

## 从这里接手

网页实验台 **V28**（[源码 5885d6a](https://github.com/kotofa-w/SRTP/commit/5885d6a5cd5bca8e6b36e3ebcceb27ce801f68f0)），新增中键环绕、视角复位、[30 Hz 预览](evidence/lekiwi/v28-preview.json)和[整机明暗层次](evidence/lekiwi/v27-model.png)。[私有 main](https://github.com/kotofa-w/SRTP/tree/main) · [当前状态](02_STATUS.md) · [功能总览](README.md) · [项目材料撰写说明](docs/DEVELOPMENT.md#项目材料撰写说明)

1. 在 Windows 文件资源管理器双击 [启动SRTP实验台.cmd](scripts/启动SRTP实验台.cmd)。若旧版仍在运行，先保存录制、关闭仿真并退出旧版。进入「采集」，用场景按钮选推物（80 毫米）或夹持（30 毫米），再开仿真，等待画面更新后取控。仿真空闲时切换会释放控制并复位场景。录制中或暂停时，先结束并保存本段。[按钮位置](evidence/lekiwi/v23-controls-20261212.png) · [操作说明](docs/DEVELOPMENT.md#srtp-实验台)
2. 在「键位图」查看键盘和 Xbox One 操作。模拟手柄已核对 LB 使能、松开 LB 后切回键盘、右杆固定视角及断连停轮。画面停止更新或比最近的发布状态落后超过 30 个仿真步时，页面撤控。仿真在线而预览连续 8 秒无新帧或明确报错时，可点「重连画面」。它保留仿真和当前录制，画面追上后手动取控。整页刷新仍可重连同一仿真。[手柄说明](docs/DEVELOPMENT.md#xbox-one-手柄) · [撤控与重连验收](evidence/lekiwi/live-preview-control-20261203.json)
3. 「暂停录制」冻结同一回合并释放控制，「继续录制」后需要手动取控。也可从暂停状态直接「结束并保存」。保存后可复位录下一段、排除重录或回看。「审核与导出」支持自定义选集。[暂停与保存](docs/DEVELOPMENT.md#srtp-实验台) · [审核与训练](docs/DEVELOPMENT.md#回看审核与训练)

## 下一步接手

优先验证 [Windows 独立客户端方案](docs/LEKIWI_NEXT_STEPS.md#windows-独立客户端方案)。目前只有设计，尚无桌面可执行文件。V28 仍是日常采集入口。

首个动作是核对 WSL 的 MuJoCo 版本及推物、夹持场景的资源依赖，在隔离 Windows 环境加载整机。先测原生窗口播放真实姿态，再接 WSL 同场景实时源，分别记录有效帧率、帧间隔和输入延迟。首轮只做性能原型，保持 30 Hz 控制和轨迹契约，结果达标后再迁移采集界面。

## 已验证

- V28 隔离 Edge＋WSL 交替按键 40 次，预览时间线约 30 次/秒，间隔中位数 33 ms，P95 为 41 ms。隔离试验发布约 60 次/秒时 WebGPU 取帧约 40 次/秒，未合入。两者均未测显示器实显。[对照数据](evidence/lekiwi/v28-preview.json)
- V27 [整机](evidence/lekiwi/v27-model.png)和[夹爪近景](evidence/lekiwi/v27-front.png)可用于桌面原型的外观对照。

- V26 键盘持控时按住中键在画面内拖动，可边驾驶边绕上层圆盘中心观察。复位时视角归初始值。[环绕实测](evidence/lekiwi/v26-orbit.png) · [验证](evidence/lekiwi/v26-camera.json)
- V25 桌面版左侧导航，窄屏顶部导航，采集、审核和实验沿用原入口。[新版布局](evidence/lekiwi/v25-review.png)
- V24 在审核表下方导出，全部导出记录按行显示，点「文件」展开下载链接。[V24 历史布局](evidence/lekiwi/v24-review.png) · [文件分组](evidence/lekiwi/v24-files.png)
- V23 双端平移默认 60 mm/s，按住 Shift 或手柄 X 微调。场景在顶部，取控和停轮并排，保存后可直接选择复位或原位续录。[保存后布局](evidence/lekiwi/v23-controls-20261212-saved.png) · [键盘和模拟手柄验收](evidence/lekiwi/v23-controls-20261212.json)

- V22 在 Edge＋WSL 核对启动前选场景、运行中切换、录制保护、暂停保存重试和回看。两个场景的实际方块边长为 80 和 30 毫米。[验收证据](evidence/lekiwi/v22-scene-switch-20261211.json)
- V21 统一两层滚轮颜色，网页单窗使用 30 毫米方块和低位开爪初态。隔离 MuJoCo 已验证对位后双爪夹持并抬升约 40 毫米。[当前状态](02_STATUS.md)
- V20 使用有明度差的部件配色，并补齐轮毂凸台及贴合网格的机械臂描边。[实际画面](evidence/lekiwi/live-preview-material-palette-20261209.png)
- V19 的轮缘来自实际滚轮轮肩，轮心取实际轴孔边。整车只强调主要轮廓与必要交界。[轮心实测近景](evidence/lekiwi/live-preview-wheel-hub-20261209.png)
- V17 的机械臂长边、底盘外缘和车轮轮缘加深，孔边减弱。Edge＋WSL 的实际预览已在初始及转动视角核对。[近景](evidence/lekiwi/live-preview-outer-contour-20261209.png) · [转动视角](evidence/lekiwi/live-preview-outer-contour-orbit-20261209.png)
- Windows 网页查看器固定为 Rerun WebViewer 0.39.0，WSL 发布端与 SDK 为 Rerun 0.26.2。服务端预览缓存 16 MB，实时查看器内存限额为 600 MB。正式 V12 验证旧 RRD、模拟手柄和同一仿真刷新后恢复。持续录制 7 分 50 秒，保存并回读 14,748 帧，采样时画面最多落后 2 个仿真步。[网页与持续录制验收](evidence/lekiwi/rerun-webviewer-v12-20261203.json)
- V13 将目录冷扫移出保存锁。注入约 1.5 秒后台扫描时，WSL 落盘到浏览器回执由 1508 毫秒降至 47 毫秒，保存期间构建的旧快照不会回填。[保存并发验收](evidence/lekiwi/experiment-desk-save-concurrency-20261203.json)
- 同分钟编号保留原有顺序和唯一性。含 39 份清单的隔离实测连续回执为 01／02／03。首次编号仍读旧清单，随后复用未变文件的元数据。[同分钟保存验收](evidence/lekiwi/experiment-desk-capture-index-20261203.json)
- 全量实验目录用 10 秒缓存。本台保存立即失效，外部改动在到期后重新发现。39 条记录和 35 条轨迹的真实目录，缓存命中中位 3.1 毫秒。V13 复用同轮已读清单后，冷读中位约 1.21 秒。[接口取样](evidence/lekiwi/experiment-desk-state-cache-20261203.json)
- 已有选集 `20261202-152634-ca34b7c1` 保留两段，共 226 帧，RTX 5060 完成 200 步训练，模型重载误差为 0。68 帧为验证集，158 帧为训练集。两段均未达到暂定推物条件。原导出和原轨迹已逐项核对哈希。[训练验收](evidence/lekiwi/experiment-desk-training-20261203.json)

- V14 的原生 Edge＋WSL 回归在录制中冻结旧帧通知，撤控后原地重建预览，继续同一录制，手动取控后再运动，最终只保存一次并回读 292 帧。首轮重连在 18 秒内未恢复，定向复验通过。[实测](evidence/lekiwi/v13-lease-diagnostics-20261203.json)
- V14 给实时预览的 SO-ARM100 网格边界和明显折边加深灰细线。Edge＋WSL 截图确认关节与夹爪边缘可辨，预览帧继续前进。[描边截图](evidence/lekiwi/live-preview-arm-outline-20261204.png)
- 正式 600 MB 配置实测约 62 分钟，查看器实际回收 214 MiB。同窗有一次租约撤控，原预览连接继续推进。手动取控后，前后移动、肩部动作与 Esc 停轮均通过，保存并回读 111,849 帧。[正式限额验收](evidence/lekiwi/v14-600mb-viewer-gc-20261208.json)

## 待验证与恢复入口

以下保留网页版及研究任务的恢复入口。

1. V15 正式 600 MB 配置已验证自然回收时继续持控及正常保存。首轮发生在回收前的一次撤控仍待定位。后续有异常时保留页面提示、两端帧号、Rerun 回收日志与浏览器、Windows、WSL 的同请求标记。[V15 短回归](evidence/lekiwi/v15-preview-isolation-20261208.json) · [V15 正式限额验收](evidence/lekiwi/v15-600mb-viewer-gc-20261208.json)
2. 实体 Xbox One 的 USB／蓝牙标准映射、回中、拔出停轮以及真人持续操控仍待实测。遇到无动作或画面卡顿时，保留页面提示、`/api/live` 的发布帧与页面已见帧，并参照现有测试入口。[开发验收入口](docs/DEVELOPMENT.md#srtp-实验台)
3. 本地已有 `rollout`。702 帧脚本检查点通过固定初态闭环，已有手部接触时序证据。探索样本对 ±10 mm 初始偏移敏感。正式接触标准、不同初态的成功率、人工示范质量和一次转向仍待验证。已有 226 帧选集可用于复查结果页。[闭环入口](docs/EVALUATION.md#固定初态-bc-闭环) · [结果](evidence/lekiwi/straight-push-rollout-20261208.json)

## 运行与数据

- 环境为 Windows Python 3、WSL Ubuntu 24.04、MuJoCo 3.3.6 和 LeRobot 0.4.0。WSL 上游与虚拟环境位于 `~/projects/lekiwi`，项目扩展通过 `scripts/run-lekiwi.sh` 同步。配置步骤见 [环境说明](docs/ENVIRONMENT.md)。
- 私有 `main` 备份源码、说明和小型验收证据。运行轨迹、选集、模型及报告位于原机 WSL 的 `~/projects/srtp-lekiwi/runs/experiment-desk/`。本地专用探针、完整日志与网页资源缓存位于 `work/experiment-desk-runtime/`。异机复用现有选集需要从原机迁移对应数据。 [项目历史](03_HISTORY.md) · [文件索引](04_FILE_INDEX.md)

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
