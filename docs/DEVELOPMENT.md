# SRTP LeKiwi 扩展开发说明

扩展位于 `extension/srtp_lekiwi`，使用上游 MuJoCo 模型和移动底盘运动学，保留上游源码。已真实完成仿真控制、脚本推物、本地LeRobot数据逐项重载和GPU小型行为克隆。当前状态以 `02_STATUS.md` 为准；完整上游遥操链路仍有短时响应与稳定性边界。

## SRTP 实验台

默认双击 [启动SRTP实验台.cmd](../scripts/启动SRTP实验台.cmd)。Windows 使用 Python 3.13，项目根目录首次安装执行以下 PowerShell 命令。已有可用环境时跳过。

```powershell
py -3.13 -m venv work/desktop/.venv
work/desktop/.venv/Scripts/python.exe -m pip install mujoco==3.3.6 PySide6-Essentials==6.12.1 psutil==7.2.2
work/desktop/.venv/Scripts/python.exe -B scripts/desktop_desk.py
```

[原生窗口](../scripts/desktop_desk.py) 复用 Desk 的会话、审核、评价和训练逻辑。通过 [NativeWorker](../scripts/desktop_worker.py) 让 WSL 持有仿真，Windows 处理输入及 MuJoCo 绘制。原生姿态流目标为 60 Hz，数据采样仍为 30 Hz。审核按记录状态回放 XY 轨迹、方块位移和关节读数。输入端写入 metadata.input，示范质量仍需人工确认。[操作顺序](../HANDOVER.md#从这里接手)

新增原生页面、弹窗和控件前，先核对[原生工作台界面规则](../AGENTS.md#原生工作台界面)，复用主界面的 Qt 方案。

### 网页版 V28

先退出原生端，再双击 [启动SRTP网页版.cmd](../scripts/启动SRTP网页版.cmd)。它使用现有 Windows Python 3 和 WSL Ubuntu-24.04，打开仅本机可访问的 `http://127.0.0.1:48766`。同一实例运行时再次双击会打开它的页面。

页面顶部可跳转到「采集」「审核与导出」「实验与结果」，浏览器后退可返回上一处。状态会继续刷新，正在查看的实验记录保持选中。实验台保存后会使目录缓存立即失效。其他程序新增或删除的记录在缓存过期和下一轮刷新后显示，服务端目录缓存最长 10 秒。

### 单窗采集

1. 采集区顶部显示当前场景和尺寸，旁边的「切换到…」按钮标明另一种场景。未开仿真时先选场景，再点「打开单窗仿真」。仿真已打开时，切换会释放控制并按新场景复位。夹持场景从低位开爪开始，推物场景用脚本推物初态。录制或暂停中先结束并保存，再切换。首用准备 Rerun WebViewer 0.39.0 网页资源，校验包并保存在项目的本地运行缓存。
2. 从画面旁的主按钮点「开始录制并控制」，或先点「取得控制」试操作。WASD 平移、Q/E 转向，兼容 Z/X。↑/↓ 或 Y/H 升降肩部，U/J 升降肘部，I/K 升降腕部。G/T 控制肩部水平，O/L 旋腕，P/分号控制夹爪。松键停止对应动作。「停轮并释放控制」、空格、Esc 和离开控制区都会释放控制，回到页面可手动取控。
3. 要中断操作时点「暂停录制」。仿真和回合计时同时冻结，控制释放，未保存的帧留在当前回合。「继续录制」接续同一回合，画面更新后点「取得控制」。也可以在暂停时直接点「结束并保存」。
4. 「结束并保存」等待落盘回执。保存失败时可重试本段。保存成功后可并排选择「复位并录下一段」或「从当前位置续录」。空闲时下方可直接「仅复位」或「关闭仿真」。回执显示回合、时长、帧数、按键数和审核状态，可标记保留、排除或排除并重录。「结束采集并回看」先处理当前未保存回合，再关闭仿真并打开所选回合。关闭浏览器标签会释放控制，会话可重连。

键盘持控时，在实时画面内按住鼠标中键拖动，水平环绕、垂直俯仰。旋转中心取底盘上层圆盘的当前中心。松开中键即停止环绕，可同时按移动键。按住手柄 LB 时使用右杆。「仅复位」「复位并录下一段」「排除并重录」恢复默认视角。原位续录和暂停继续保留视角。若在未取控时直接拖动或缩放查看器，复位时会重新加载预览，复位开录会先等待画面追上。

单窗默认平移 60 mm/s、转向 26°/s。关节目标变化率为键盘 42°/s、手柄满幅 72°/s，均受仿真限幅。按住键盘 Shift 或手柄 X 将运动指令降至约三分之一，松开恢复，视角速度不变。手柄仍需 LB 使能。手柄轮询间隔 16 ms，物理控制与采样仍为 30 Hz。独立终端键位和速度不变。

暂停、继续、结束保存借鉴 rosbag2 的录制状态和 LeRobot 的回合边界。空格和 Esc 继续用于停轮并释放控制，避免焦点位置改变快捷键含义。停轮保护触发时，当前回合仍可继续记录。[rosbag2 录制服务](https://github.com/ros2/rosbag2/tree/rolling#controlling-recordings-via-services) · [LeRobot 键盘操作](https://huggingface.co/docs/lerobot/en/il_robots#4-keyboard-controls-during-recording) · [OBS 焦点问题](https://github.com/obsproject/obs-studio/issues/5445)

实时画面由本机 Rerun Web Viewer 绘制。机械臂长边、轮肩和轮毂凸台外沿取实际网格截线，轮心轴孔用更细的线，其他小孔主要由网格显示。边线随初始网格发送一次，并沿用对应刚体的位姿。WSL 同一 MuJoCo 实例负责物理步进、动作和采样，查看器接收几何与姿态。页面显示实测底盘速度，下方的试采时长用于独立窗口试采。[实际画面](../evidence/lekiwi/v23-controls-20261212.png)

实时预览参考 Blender Workbench 按物件或材质稳定赋色的做法。深蓝黑背景下，青色上臂、浅色下臂和蓝灰底盘围绕橙色目标区分层次。地面每格 50 mm，预览地面边缘不代表仿真边界。配色仅用于可视几何。[Blender Workbench](https://docs.blender.org/manual/en/latest/render/workbench/color.html) · [Drake 几何角色](https://drake.mit.edu/doxygen_cxx/group__geometry__roles.html)

关键部件同时靠明度、形状和细轮廓区分。用彩色与灰度实拍核对相邻部件，参考 W3C 的相邻色对比计算检查代表性平涂区域。该方法用来筛查 3D 画面中易混淆的部件，实际明度还受光照、遮挡和视角影响。[W3C 色彩使用](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html) · [W3C 非文本对比](https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html) · [Crameri 等人的色彩可读性研究](https://doi.org/10.1038/s41467-020-19160-7)

取控时，方向键、翻页键、鼠标滚轮和中键由实验台拦截页面滚动。按 Esc 释放控制后，页面滚动和鼠标操作预览恢复。

按键变化依次进入物理步进，心跳单独续租。按键过期、输入法开始组字、画面停止更新或失焦时，页面会释放控制。画面仍更新但落后超过 30 个仿真步时，页面也会释放控制并提示画面正在追赶。恢复后点击「取得控制」再操作。刷新页面会重新连接同一个运行中的仿真。仿真在线而预览连续 8 秒无新帧或明确报错时，可点「重连画面」。正在录制的回合会继续，画面追上后再手动取控。WSL 0.26.2 预览服务保留 16 MB 资源和历史缓存。网页实时查看器配置了 600 MB Rerun 内存限额。已保存回合仍从审核区回看。更新代码后请先退出已运行的旧版实验台，再双击启动入口。

### Xbox One 手柄

采集区的「键位图」可切换键盘和 Xbox One 图例。键盘按实体键区排列，用颜色区分底盘、机械臂和停轮。手柄正面图居中，左右引线标出对应动作。窄窗放大手柄，详细动作显示在下方。打开图例会释放遥操作，关闭后可重新取得控制。 [Minecraft 键盘图](https://www.minecraft.net/en-us/article/minecraft-controls) · [Destiny 2 手柄图](https://www.bungie.net/en/guide/destiny2) · [Forza Horizon 5 游戏教学截图](https://www.topgear.com/car-news/gaming/forza-horizon-5-heres-how-unlock-online-mode)

先在 Windows 连接手柄，再回到本机实验台页面按一个手柄键。设备出现在连接提示后，点「取得控制」。右杆回中后可直接操作视角。运动前松开 LB，并让左杆、扳机、十字键和 Y/A 回中。按住 LB 使能运动，松开停止手柄运动。B 停轮并释放控制，拔出或失焦也会撤控。切换底盘与机械臂模式时，先将运动键回中。

| 模式 | 操作 |
| --- | --- |
| LB | 左杆前后、横移，十字键左右转向 |
| LB＋RB | 左杆控制肩部，十字键左右旋腕、上下屈伸腕，Y/A 升降肘部，LT/RT 控制夹爪 |
| 右摇杆 | 左右环绕，上推抬高视线、下推增加俯视 |
| B | 停轮并释放控制 |

手柄右杆视角围绕底盘与方块初始位置的中点，中心略高于底盘。它在开启单窗时计算一次。实验台通过预览几何的逆变换实现环绕，轨迹仍取 MuJoCo 物理坐标。

双摇杆沿用游戏常见布局，按住使能沿用 ROS 2 遥操作做法。网页读取标准 Gamepad 映射，以 XInput 圆形死区作为起点。保存时区分键盘、手柄和混合来源，原独立 WSLg 试采继续采用原键位。 [Halo 控制说明](https://support.halowaypoint.com/hc/en-us/articles/4407649252116-Guide-to-Halo-Infinite-Game-Settings) · [ROS 2 teleop_twist_joy](https://github.com/ros2/teleop_twist_joy) · [W3C Gamepad](https://w3c.github.io/gamepad/#remapping) · [Microsoft XInput](https://learn.microsoft.com/en-us/windows/win32/xinput/getting-started-with-xinput#dead-zone)

### 回看、审核与训练

1. 「审核与导出」默认打开最近结束的采集会话，手动选择其他会话后可继续查看。上方显示待审核、保留和排除数量。每行显示回合、时长、审核和回看，展开「详情」可查看来源、结束原因和帧数。旧回合的近似时长按原控制频率计算，并显示「约」。
2. 将需使用的回合标为「保留」。点「导出全部保留（N）」纳入同会话全部保留回合，或打开「自定义选集」勾选其中一部分。每次可导出 1–100 段，保留原采集顺序、源轨迹哈希及合并帧边界。排除标签和导出均保留原始文件。
3. 审核表下方的「全部导出记录」汇总各会话选集。点击每行右侧的「文件」展开模型与报告、数据与来源、运行日志。可直接「查看实验记录」或「评价并训练」。训练复用选集的 LeRobot 数据，评价、训练、模型与报告继续关联在该选集。运行结果表显示原回合标签和已记录的训练或验证归属。失败后可从原选集重试评价与训练。

### 评价与训练

- **已有轨迹**：选择“新建实验”和一条轨迹，可只评价、导出并 GPU 训练，或一键执行三步。首次可选 `scripted-collection`，记录会标记“脚本轨迹”。新建使用默认参数，也可从原记录点击“沿用参数新建”。训练使用刚导出的回读数据，固定为现有 200 步 MLP BC。只有一个回合时，训练报告标为 `training-only`。
- **独立窗口试采**：在「实验与结果」选择「新建实验」，展开「高级操作」设置参数和启动 WSLg 试采。默认时长 30 秒。在交互终端操作，按 Q 或等限时结束保存，之后进行人工复核。
- **结果与退出**：打开或刷新时恢复本浏览器上次选择，任务状态继续刷新。页面提供逐段评价、报告、模型和「打开产物目录」，可展开详细路径和日志。重复执行已有记录会复用已生成的步骤。关闭浏览器标签后任务仍会运行，空闲时可用「退出实验台」停止服务。

记录、运行日志和产物存放在 WSL 的 `~/projects/srtp-lekiwi/runs/experiment-desk/<记录编号>/`。每次执行使用新的阶段子目录，原始轨迹保留原处。实验台复用 `run-lekiwi.sh` 的评价、导出和训练入口，以及下文的试采脚本。LeRobot 导出和训练以离线方式启动。平面评价和训练误差仅用于评价记录与训练链路。

开发验收可在实验台打开后以可加载 Playwright 的 Node.js 运行 `node scripts/check-experiment-desk.cjs`。检查使用本机 Edge、已有脚本轨迹及新增输出目录，结束时退出实验台。普通使用无须安装 Playwright。

单窗采集回归使用 `node scripts/check-experiment-desk-live.cjs`，通过 Edge 按键驱动 WSL 仿真，验证三种视口、同一实例三次采集、独立停轮、保存和关闭失败后重试，以及进入所选回合的回看。设置 `SRTP_DESK_HEADED=1` 启用有头 Edge，`SRTP_DESK_SCREENSHOT_DIR` 保存截图。只检查采集与回看时可设置 `SRTP_DESK_EXPORT=0` 跳过批量导出。

设置 `SRTP_DESK_GAMEPAD=1` 可切换到手柄回归。脚本注入标准 Xbox 输入、实际驱动 WSL 仿真，并验证运动、停轮、输入来源和固定视角。设置 `SRTP_DESK_CAMERA_SCREENSHOTS` 可截取回中、右杆上推和下推的画面。实体设备的 USB、蓝牙行为及中位漂移需另行实测。

同机延迟取样需在 Windows 启动实验台前设置 `SRTP_LIVE_TRACE=1`，在运行检查脚本的终端设置 `SRTP_DESK_HEADED=1`，再运行 `node scripts/check-experiment-desk-latency.cjs <配置标签> <新 JSON 路径>`。使用空闲实验台，脚本完成后关闭本次仿真和实验台。可用 `SRTP_LIVE_PREVIEW_BATCH_MS` 在启动实验台时选择 10 或 200 ms。采样口径和结果见 [第一阶段验收](../evidence/lekiwi/collection-latency-20261202/README.md)。

审核和导出回归使用 `node scripts/check-experiment-desk-review.cjs`，默认复用界面第一阶段的会话，检查两种选集入口并实际导出一次。可用 `SRTP_DESK_REVIEW_SOURCE` 指向其他兼容的验收记录。设置 `SRTP_DESK_TRAIN_BATCH` 为已有的 75 帧训练验收选集编号，可重查该选集的既有训练结果。

## 项目材料撰写说明

| 写作内容 | 已有证据与适用范围 |
| --- | --- |
| 系统实现 | 可描述 Windows 界面、WSL MuJoCo、Rerun 实时预览、单窗遥操作、NPZ 采集、审核和 LeRobot v3 导出。用本页的数据契约列明仿真状态、目标动作、单位与回合边界。 |
| 操作与长时性能 | 正式 V14 配置录制约 62 分钟，查看器实际回收 214 MiB，轨迹回读 111,849 帧。回收同窗有一次租约撤控，恢复后可手动取控。区分 Rerun 内部释放量、WASM 线性内存和 Edge 私有内存，图表标明测量口径。自动化间歇输入的成绩适用于该次测试，长时真人体验待测。[正式配置](../evidence/lekiwi/v14-600mb-viewer-gc-20261208.json) · [历史时序](../evidence/lekiwi/v13-lease-diagnostics-20261203.json) |
| 推物与学习 | 脚本推物可报告实测接触与位移，存量轨迹离线评价报告前移和横偏。702 帧脚本数据训练的 BC 模型在固定初态闭环满足暂定平面条件，并取得逐物理步接触证据。226 帧实验台选集的两条源轨迹均未通过暂定推物阈值，其训练和重载用于核对数据链路。正式策略成功率、可靠持续接触、转向和真人示范仍待验证。[闭环与评价协议](EVALUATION.md#固定初态-bc-闭环) · [训练验收](../evidence/lekiwi/experiment-desk-training-20261203.json) |

记录测试时使用的版本、输入来源、运行时长、实际回读帧数及失败现象。对照结果应给出测量区间和具体配置。最新范围以[当前状态](../02_STATUS.md)为准。

## 模块与契约

| 文件 | 职责 |
| --- | --- |
| `simulation.py` | 构建单方块场景，封装关节/轮速控制、物理步进和状态读取 |
| `bridge.py` | 127.0.0.1 state-only ZMQ桥接，保留官方LeKiwiClient协议、实际watchdog停轮 |
| `teleoperation.py` | 默认TTY终端输入，可选WSLg窗口回调；复用上游 `ArmTeleop`，方向命令超时归零 |
| `live_session.py`、`live_view.py` | 单窗控制与录制、租约保护、Rerun 几何和姿态发布 |
| `review_view.py`、`review_batch.py` | 轨迹 RRD 回看、校验选集、组合并导出原回合 |
| `pushing.py` | 确定性低位手部推物，检查接触和水平位移，保存脚本轨迹 |
| `rollout.py` | 复用训练检查点做 CPU 闭环推理，保存轨迹与逐物理步接触指标 |
| `data.py` | 保存 NPZ、转换本地 LeRobot v3 数据并重载核对 |
| `learning.py` | 小型 PyTorch MLP 行为克隆，按 episode 划分、保存与重载检查 |
| `evaluation.py` | 已有轨迹的直线推物离线指标，不推断接触或策略成功 |
| `cli.py` | `check/viewer/teleop/push/collect/dataset/train/evaluate/rollout` 命令路由，`push --show`可显示真实推进 |

`Simulation(Path(run_dir))` 生成场景；`send_action(array9)` 返回实际裁剪后的命令；`step(seconds)` 推进物理；`get_observation()` 返回状态、物体四元数和仿真时间。模型与数据保留为 `sim.model`、`sim.data`，方便必要的物理检查。

动作顺序固定为 6 个臂关节目标角度，再加机体坐标系 `vx/vy` 和 yaw 角速度。臂关节及 yaw 角速度用度、度/秒；平移用米/秒。底盘平移限幅 ±0.1m/s，旋转限幅 ±30°/s，关节目标按模型 actuator 范围裁剪。

## 本地轨迹

NPZ 必需数组如下；关节顺序均为肩部水平、肩部升降、肘、腕部屈伸、腕部旋转、夹爪。

| 数组 | 形状与内容 |
| --- | --- |
| `states` | `[N,15]`：臂关节实测角度6项、base x/y/yaw、object x/y/z、base vx/vy/yaw速度 |
| `actions` | `[N,9]`：臂关节目标角度6项、base vx/vy/yaw速度 |
| `timestamps` | `[N]`，仿真秒数 |
| `episode_index` | `[N]`，整数 episode 编号 |
| `object_quat` | `[N,4]`，物体姿态 `w,x,y,z` |

位置用米，base yaw 用弧度，关节角度用度，yaw速度用度/秒。状态包含仿真器直接提供的物体位置，属于已知状态输入；目前不包含相机图像，不能声称完成视觉策略。

键盘采集调用 `save_trajectory(path, rows, source='keyboard')`；被动窗口来源为 `passive-viewer`。`push_demo(run_dir, seed=0)` 直接保存 `trajectory.npz` 与 `pushing_metrics.json`，来源为 `scripted`。目前推物姿态和起点确定，seed只记录；`collect`用0.04/0.045/0.05m/s三个速度生成三集702帧，但仅有速度差异，不能视为充分多样的专家示范。

默认终端输入需TTY，使用 `--input terminal`；窗口回调通过 `--input window` 显式选择，避免WASD与viewer内置快捷键冲突。实际接口输入测试捕获8键、2345帧，其中6帧有非零底盘动作，肩部变化6°、base约1.02cm。该测试验证输入传递，不是人类专家采集。

## 人工推物试采入口

2026-11-17：入口与自动检查完成。用户选择稍后亲自采集，当前没有新增人工示范。

在项目目录的 Windows PowerShell 7 交互终端运行：

```powershell
pwsh -NoProfile -File .\scripts\start-lekiwi-trial.ps1
```

默认运行最多 30 秒，可用 `-Seconds 60` 调整。启动前按 Enter，图形窗口打开后等待终端的 `TELEOP_READY`，保持键盘焦点在终端。W/S 前后、A/D 横移、Z/X 转向；空格清除当前按键指令，Q 保存退出。默认速度 0.04 m/s，R/F 调整速度；GT、YH、UJ、IK、OL、P/分号分别控制六个关节。初次尝试可先保持臂姿态，按住 W 接近并推动方块，再按空格、Q 结束。

启动器每次创建带时间与随机后缀的 `~/projects/srtp-lekiwi/runs/human-trials/trial-*` 目录，终端打印完整路径。`trajectory.npz` 与同名 JSON 保存动作、状态及来源，`keyboard-events.json` 保存输入事件。Q、窗口关闭、正常限时退出和 Ctrl-C 均尝试保存已有帧；强制结束进程或断电不保证保存。记录前拒绝已有 NPZ 或 JSON；不带 `.npz` 后缀的记录路径报错。

`teleop --scene push` 和脚本 `push_demo` 共用 `prepare_push_scene`：底盘静置、低位臂姿态、相同方块相对位置、初始无机器人接触。控制器关节目标同步至该姿态，首帧不会回零；默认 `teleop` 保留原始场景。记录末帧补入停止底盘指令；中断发生在观测后、步进前时替换同时间帧，避免重复时间戳。它不等于证明物理速度已经归零。

JSON 的 `source=keyboard` 表示输入接口，`metadata.operator_verified=false` 不自动认定为人工示范。实际操作后，需复核是否由人操作、场景、退出原因、轨迹和目标完成情况；失败尝试也保留。人工任务质量和专家资格不由按键次数推断。该记录未逐物理步累计接触，离线评价仍不能证明持续接触。

取得启动器打印的目录后，将以下 `TRIAL_DIR` 替换为完整 Linux 路径，在 Windows 终端评价本段轨迹：

```bat
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh evaluate --dataset TRIAL_DIR/trajectory.npz --output TRIAL_DIR/evaluation
```

评价目录需未包含旧报告。当前门槛仍是前进至少 5 cm、采样横向偏移不超过 2 cm，属于暂定工程基线。

可重复的自动检查（不生成或宣称人工示范）：

```bat
wsl.exe -d Ubuntu-24.04 --exec env PYTHONPATH=/home/kotofa/projects/lekiwi/packages/lekiwi_teleoperate /home/kotofa/projects/lekiwi/.venv/bin/python /mnt/d/Agent/Chatgpt/SRTP/scripts/check-lekiwi-trial.py
```

证据 `evidence/lekiwi/trial-entry-20261117/final-check.json` 覆盖初态一致、首帧目标、按键过期/空格停止、防覆盖、中断时间戳和脚本推物回归。`terminal-check.json` 为 PTY 自动输入的 Q/Ctrl-C 图形入口检查（各 12 帧，均不是人工示范）；`cli-smoke.log` 为两秒限时窗口检查。检查用轨迹位于 WSL 的 `runs/trial-terminal-check-20261117` 和 `runs/trial-entry-check-20261117`，与 `human-trials` 分开；纯回归临时目录已自动删除。

## 推物验收

脚本只在 episode 初始化选择臂姿态与方块位置，随后通过关节和轮子 actuator 推动。验收要求手部实际 contact 累计大于0、方块水平位移大于0.02m，且底盘等非手部不能接触方块。指标按每个物理步累计，接触条目数与接触步数分别记录。

`work/push_verified_01` 的实际结果为 234 帧、7722 个物理步、手部接触3931步、位移0.06553655m。没有初始化重叠、非手部接触、外力或初始化后的object qpos改写。最初姿态搜索探针位于 `work/push_search.py`；正式版额外前移方块留间隙，消除了搜索阶段原始方块可能重叠的疑点。

该轨迹是脚本控制的流程样本，不是人工示范、成功率实验或研究性能指标。

## 数据转换与训练入口

以下以 Windows CMD 为例，全部保存在本地，不登录或上传 Hugging Face Hub。执行前先完成学习依赖安装。

```bat
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh collect --output /home/kotofa/projects/srtp-lekiwi/runs/collect-01
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh dataset --dataset /home/kotofa/projects/srtp-lekiwi/runs/collect-01/demonstrations.npz --output /home/kotofa/projects/srtp-lekiwi/runs/export-01
wsl.exe -d Ubuntu-24.04 --exec bash /mnt/d/Agent/Chatgpt/SRTP/scripts/run-lekiwi.sh train --dataset /home/kotofa/projects/srtp-lekiwi/runs/export-01/lerobot-roundtrip.npz --output /home/kotofa/projects/srtp-lekiwi/runs/train-01
```

`dataset` 写 `--output/lerobot`，创建 LeRobot v3 state-only 数据，`use_videos=False`。来源默认从NPZ同名JSON sidecar的`source`读取，缺失时为`unspecified`。转换后重载并比对状态/动作，再输出 `lerobot-roundtrip.npz` 和本地指标。`local/srtp-lekiwi` 是数据元标识；代码不调用 `push_to_hub`。已验收产物为 `~/projects/srtp-lekiwi/runs/dataset-verified/lerobot`；对应roundtrip实际用于训练。

`train` 默认在 CUDA 上训练200步、batch128、两层隐藏层宽度64的 MLP，输出 `--output/bc/bc_model.pt` 与 `training_metrics.json`。这是状态行为克隆，不是上游 ACT。CUDA不可用会明确报错；CLI主入口不提供CPU回退参数。

直接使用学习模块时可显式指定CPU、步数等参数。以下在 Ubuntu 终端执行：

```bash
PYTHONPATH=/mnt/d/Agent/Chatgpt/SRTP/extension ~/projects/lekiwi/.venv/bin/python -m srtp_lekiwi.learning demo.npz outputs/bc-test --device cpu --steps 200
```

至少两个episode时才按episode留出验证集，标准化仅使用训练集；单episode指标标为 `training-only`。保存后重新加载权重与归一化参数，并核对同批输入输出。指标记录训练/验证误差、用时、设备、PyTorch/CUDA版本及重载误差；CPU运行不能标记GPU通过。没有人为设置“loss必须下降”或模型效果门槛。

已验收训练在RTX5060、torch2.7.1+cu128/CUDA12.8上完成200步，用时15.46秒；episode[0,1]训练468帧、[2]验证234帧，normalized MSE分别0.03494/0.15520，重载误差0。模型位于 `~/projects/srtp-lekiwi/runs/training-verified/bc`。这不证明模型闭环推物成功。首次TorchCodec导入缺少`libavdevice.so.60`，安装系统FFmpeg6.1.1后完成数据与训练验收。

## 修改与检查

直线推物任务、指标定义与 `evaluate` 复现命令见 [EVALUATION.md](EVALUATION.md)。该入口只读取已有轨迹，输出含输入 SHA-256 的逐 episode 报告；不需要重跑仿真或训练。

修改 Windows 的扩展源后通过 `run-lekiwi.sh` 同步运行，避免直接编辑 Linux 副本。控制改动检查对应物理响应；推物改动检查接触来源与位移；数据改动做一次导出重载；学习改动检查实际计算、保存重载及episode隔离。使用新输出目录保留已有证据，不反复跑无关下载或完整链路。

上游录制脚本 `lekiwi_lerobot_record` 结尾无条件 `push_to_hub()`，其默认可创建公开数据集，不能替代当前本地采集入口。上游相机数据质量、ACT训练、策略闭环执行、泛化评测与ROS 2桥接尚未由这些扩展入口证明。

上游host原样启动与官方client已真实读写，底盘响应约0.02996m/s；默认1ms物理步和双相机渲染使仿真时间明显慢于墙钟，6秒肩部变化0.32688°未达预设2°门槛。配置10ms虽产生更大数值变化，但host报告QACC数值发散，整次结果拒绝。原探针仅设响应下界，一度把发散当成响应；读日志后纠正为`passed=false`，保留原样本并加幅值保护。证据为 `evidence/lekiwi/upstream-client-smoke-02.json`、`-03.json`及host日志；未改上游代码。另发现上游`stop_base()`仍为TODO，不能把watchdog日志当作停轮证明。测试已显式发零命令并终止host，5555/5556无监听；不继续重试该路线。

新增本地适配`bridge.py`复用已验证`Simulation`：30Hz每帧推进约1/30秒、内部物理步保持1ms，避免上游每渲染帧仅推进1ms的问题。默认只绑定127.0.0.1，命令15555、观测15556；flat observation为6个关节角度和3个底盘速度，不伪造图像。1秒无命令实际将底盘速度目标清零，保留机械臂目标。官方`LeKiwiClient`配置`cameras={}`及`port_zmq_cmd=15555, port_zmq_observations=15556`即可连接。

该适配已一次真实通过：肩变化10.01509°、底盘峰值0.026763m/s；停发1.8秒后速度约6.91e-9m/s，肩仍10.01255°。验收同时检查响应下界和合理幅度；host退出0，端口已释放。证据为`evidence/lekiwi/bridge-smoke.json`与`bridge-host.log`，复现入口`work/bridge-smoke.py`。这是适配bridge通过，不能改写为上游原版host完整通过。
