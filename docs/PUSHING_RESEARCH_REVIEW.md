# 连续推物研究建议稿 · 从控制分配到箱体转向

2026-12-20（香港时间）｜对应[规划 v2.2](RESEARCH_ROADMAP.md)｜仿真研究建议，未运行新实验

**优先做刚板 T3 同起点三组整程对照。** 控制器能否把目标动作传到推板、推板能否把运动传到箱体，是两个需要分别观测的问题。先用已有代码记录这两段，再决定是否值得引入优化器、调整接触模型或扩采示范。首轮无需增加模型、传感器或求解器依赖。

## 哪些证据改变了规划

| 现有证据 | 对研究设计的影响 |
|---|---|
| [柔性板基准](CONTINUOUS_PUSH_TASKS.md)的 T3、T4 各 3/3，T5 三次几何接触均超过 99% 仍 0/3 | 旧成绩证明较小转角有可用起点。刚板要重新配对。连续接触、箱心走线和终点姿态各自报告。 |
| [583 的离线复算](../03_HISTORY.md#p1-p2-20261219)中 7.500 s 起平移指令连续 315 拍到限，9.833 s 横差才超过 5 mm，轮速目标未到限 | 优先区分指令分配、实际执行和接触传力。时间先后仅提供排查顺序。 |
| [腕滚几何](KINEMATICS.md)每度只使板心横移约 0.148 mm，却改变水平法线约 0.962°。W7 的 10 mm 局部方向变化约 1.053° | 10 × sin(1.053°) ≈ 0.184 mm，与局部横差改善近似重复。重点看弯段后续是否持续收敛、是否单侧卸载和能否停稳。 |
| [接触修正](../03_HISTORY.md#geometry-timing-20261219)显示旧档差 1 ms。箱体摩擦参数从 0.3 改到 0.7 时两接触对有效值仍为 0.8 和 1.0 | 旧档只做可恢复的几何复核。新试验用求解时刻受力，先检查实际接触参数是否变化，避免无效的摩擦分组。 |

<a id="p3"></a>
## P3 建议实验单

**适用范围。** 固定刚板，完整复位，35 mm 前导、160 mm 半径左转 30°、25 mm 出口。总参考长度约 143.8 mm。T3、T4、T5 的圆弧曲率相同，增加转角主要延长持续转向的路程，也会改变时间余量。若 T3 顺利而 T4 失效，先对齐前 30° 圆弧，再查后续误差累积及制动。T3 的出口直线不能与 T4 的后半弧直接配对。

1. **登记。** 建议先用五个新开发起点做探索，包含居中、横偏正负、偏航正负。幅值取既有可复位范围内的代表值，运行前登记具体值、版本、共同初态、控制参数、非退化容差和终止规则。每个起点跑固定臂 G0、加肩旋 G1、再加腕滚 G2，共 15 回合。镜像只记作对称检查。这个规模用于发现问题，不估总体成功率。排除封存组，数据不混入旧正式分母。
2. **共同控制。** 三组共享箱心参考、板面目标生成、控制周期、动作限幅与安全保护。只开放指定轴，关闭轴维持座入目标。记录请求、分配、裁剪、实测四者及时间戳。确认新增自由度确实产生了动作。若没有激励，只能判断当前规则未用到该轴。
3. **结果。** 每个起点按 G1 对 G0、G2 对 G1 列主动到站、原七项、保护停或超时、余程、箱心横差 RMS/峰值、终点位置和偏航、断触、对中、平滑度。先报成功转换与退化，再在共同站位比较走线。保留全程图和失败尾段。配对差取新增组减参照组，误差类负值为改善。正式门槛沿用[任务规则](CONTINUOUS_PUSH_TASKS.md)和[规划](RESEARCH_ROADMAP.md)，诊断曲线不另设早停线。
4. **归因。** 同一回合输出两张图。按时间并排画命令与实测、限幅、载荷中心、对箱心力矩和滑移。按站位画实际箱心走线、板箱相对偏航和剩余距离。回退或停滞段保留时间顺序。只在法向承力可靠时解释合力角和载荷中心，空载记缺测。逐点力用世界系对箱体的力，净力矩为各点力臂叉乘力再加局部力偶，已有合计量不重复相加。两端反向滑移可能在平均值中抵消。
5. **复核。** 若一种协同方式在多个起点改善走线且没有明显退化，再用新初态逐项改变板箱或地箱有效摩擦。核对另一接触对和轮地条件不变。若三个方案都好且差异很小，进入 T4。若 G0 占优就保留固定臂。接触硬保护、限位和急停始终生效。

## 失败后选哪条技术路线

| 首先出现的持续现象 | 最小区分试验 | 决策边界 |
|---|---|---|
| 到贴稳前就分叉 | 对齐复位、首次承力和座入姿态，核对传感与执行时钟 | 保留失败。共同接近问题先单独处理，避免归因给尚未开放的关节。 |
| 请求被裁剪，板面速度也跟不上 | 用同一实测姿态与目标离线比较当前分配和受限最小二乘。以允许轴的雅可比拟合板面平移、水平法线角速度，加入速度、轮速、关节余量和相邻动作变化约束 | 报任务残差、激活约束与耗时。若离线残差改善才做独立闭环。轨迹回放无法证明箱子会转好。 |
| 板面跟得上，箱体继续外漂 | 分开比较板面几何中心、承力中心、合力方向和对箱心转矩，并对照同点相对切速 | 同样的合力可能产生不同转矩。若偏载与偏航有稳定先后关系，再安排单因素干预。仿真接触真值仅诊断。 |
| 同一局部动作在不同相位效果反转 | 用新开发回合按相位估计局部动作响应。若短期增益伴随后续损失，再做短时域预测对照 | 确认能完整恢复物理状态、控制缓存和时钟。候选与原控制同限幅，单报超时和求解代价。 |
| 弯中表现相似，末端失败 | 复核投影余程、可用制动距离、末速及停止来源 | 优先调整独立开发组的整段速度安排。保留原时限及静置评分。 |

## 文献、数据和开源实现选读

按改变项目决策的顺序排列。论文、代码与数据分别链接。标为题录的条目仅核对题名及出版记录，作为扩展阅读。仓库核查限于公开说明或源码，未安装运行这些机器人方案。许可标注仅针对对应仓库，模型和数据另查条款。

### 稳定接触和移动推物

| 来源 | 可借鉴之处与限制 |
|---|---|
| Lynch & Mason (1996) [Stable Pushing](https://doi.org/10.1177/027836499601500602) · Lynch (1999) [Locally controllable manipulation](https://doi.org/10.1109/70.760353) | 多点稳定推强调相对位姿。连续同面接触仍可能滑移。切换推边的可控性结论不能直接用于限定同面的 T5。 |
| Yu 等 (2016) [高保真平面推物数据论文](https://doi.org/10.1109/IROS.2016.7758091) · [MIT MCube 数据](https://mcube.mit.edu/push-dataset/) | 参考其同步位姿、力、材料、形状、接触位置、方向及速度等设计。材料和推具不同，不直接用其摩擦值或训练标签。 |
| Zhou 等 [极限面辨识](https://arxiv.org/abs/1602.06056) · [多接触模型](https://arxiv.org/abs/1705.10664) · [PlanarManipulationToolBox](https://github.com/robinzhoucmu/PlanarManipulationToolBox) | 在准静态假设下检验合力、力矩和箱体速度关系。先看稳态弧段，剔除冲击段仅用于辨识，整程评分不删。MATLAB/CVX，许可需另核。 |
| Heins & Schoellig (2024) [Force Push](https://doi.org/10.1109/LRA.2024.3414180) · [MIT 控制源码](https://github.com/learnsyslab/force_push/blob/e330c8a06683e07cf2b6e33499ee6c0a2b2480a6/src/force_push/control.py) | 首读 PushController.update，比较合力方向与路线切向。单点推具和宽板的转矩不同，推点轨迹不能代替箱心。原 ROS/PyBullet 环境不迁入。 |
| [Pushing corridors](https://doi.org/10.1007/s10514-018-9804-8) · [在线组合预测模型](https://arxiv.org/abs/1910.08181) | 若不同摩擦下响应方向不稳，先比较局部线性预测与加残差模型的留出误差。不得用测试起点校正并报告为零样本泛化。 |
| [两点接触稳定推](https://doi.org/10.1109/URAI.2018.8441810) · [Pushing in the Dark](https://doi.org/10.1109/LRA.2024.3414279) · [全向移动机械臂推力与虚拟姿态角](https://doi.org/10.1541/ieejjia.20250398)（题录） | 后续分别追查双点承力、触觉反馈、全向底盘与臂协同。实体力觉条件尚未确认。 |

### 从运动分配到预测控制

| 来源 | 项目接入建议 |
|---|---|
| MuJoCo 3.3.6 [接触模型](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#contact) · [接触参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#contact-parameters) · [mj_contactForce](https://mujoco.readthedocs.io/en/3.3.6/APIreference/APIfunctions.html#mj-contactforce) | 对照[现有记录器](../extension/srtp_lekiwi/plate_contact.py)核查接触坐标系、力的对象与方向、摩擦混合规则。当前记录器只支持 Euler、盒形板箱。 |
| Haviland 等 [整体式移动操作](https://arxiv.org/abs/2109.04749) · [NEO](https://github.com/jhavl/neo) · [mink 速度 QP](https://github.com/kevinzakka/mink/blob/main/src/mink/solve_ik.py) · [OSQP](https://github.com/osqp/osqp) | 在[已有雅可比](../extension/srtp_lekiwi/kinematics.py)上做小规模受限分配。mink 1.4.0 的[依赖](https://github.com/kevinzakka/mink/blob/main/pyproject.toml)要求 MuJoCo ≥3.10.0，当前 3.3.6 仅借鉴建模。速度可行仍需验证实际传力。 |
| [Planning Through Contact 论文](https://arxiv.org/abs/2402.10312) · [HybridMpc 源码，MIT](https://github.com/bernhardpg/planning-through-contact/blob/a3998f25b2868d865ec98b2b2dca38032b93e40b/planning_through_contact/simulation/controllers/hybrid_mpc.py) | 可借鉴粘着、左滑、右滑分型。宽板两端可同时处于不同状态，先逐点分析。无需把整套 Drake 规划器接进固定路线。 |
| Moura 等 [CasADi 带噪路径跟踪](https://github.com/joaomoura24/pusher_slider/blob/990ddf20599db1b9a8785d45ff5c1add62e37ba5/examples/main_tracking_with_noise.py) · [UNO Push](https://doi.org/10.1109/IROS58592.2024.10802843)（题录） | 对比已知模型与在线估计两条 MPC 路径。前者是单滑动接触，复用前核许可。仅在有可验证预测模型后考虑。 |
| [Predictive Sampling](https://arxiv.org/abs/2212.00541) · [MJPC 采样规划器，Apache-2.0](https://github.com/google-deepmind/mujoco_mpc/blob/main/mjpc/planners/sampling/planner.cc) · [pytorch_mppi，MIT](https://github.com/UM-ARM-Lab/pytorch_mppi) | 可先在相同状态离线比较有限候选序列。MJPC 需适配任务残差和状态转移，MPPI 需批量动力学。均未验证能跟上本机 33/34 ms 控制节拍。 |

### 示范学习、视觉与部署

| 来源 | 项目接入建议 |
|---|---|
| [Push-T 环境](https://github.com/huggingface/gym-pusht/blob/main/gym_pusht/envs/pusht.py) · [Diffusion Policy 论文](https://arxiv.org/abs/2303.04137)与[代码](https://github.com/columbia-ai-robotics/diffusion_policy) | 可测试动作块、图像窗口及滚动执行。二维目标点和目标覆盖率无法检验本项目的持续接触、规定路线及主动停车。扩散策略另列。 |
| [Tong 等 CFM](https://arxiv.org/abs/2302.00482) · [TorchCFM，MIT](https://github.com/atong01/conditional-flow-matching) · [Push-T 同数据比较](https://github.com/factotumXD/Push-T-with-Flow-Matching-and-Score-Matching) | B 回归动作块，C 在相同条件和相同维度上学习噪声到示范动作块的速度场。先固定采样步数和随机种子，单报推理耗时。跨样本最优传输重排须同步保留条件。 |
| [SmolVLA](https://arxiv.org/abs/2506.01844) · [LeRobot 动作块实现](https://github.com/huggingface/lerobot/blob/main/src/lerobot/policies/smolvla/modeling_smolvla.py) | 借用时间采样、掩码和动作块接口。先核对[旧执行器](../extension/srtp_lekiwi/flow_closed_loop.py)能否实际下发所选关节，不引入语言模型。 |
| [UMI](https://arxiv.org/abs/2402.10329) · [实机时间对齐](https://github.com/real-stanford/universal_manipulation_interface/blob/main/eval_real.py) · [RTC 论文](https://arxiv.org/abs/2506.07339)与[实现](https://github.com/huggingface/lerobot/blob/main/src/lerobot/policies/rtc/modeling_rtc.py) | 7.5 Hz 图像约跨四个控制拍。按帧号统计新图与重复使用，拆分取图、接收、推理、执行延迟。只有推理断档才试 RTC，旧图不能靠动作拼接更新。 |
| [ViSP 视觉伺服](https://github.com/lagadic/visp/blob/master/example/servo-viper850/servoViper850Point2DCamVelocity.cpp) · [OpenCV 标记姿态](https://github.com/opencv/opencv/blob/4.x/samples/cpp/tutorial_code/objectDetection/detect_markers.cpp) | 先在影子模式评估误差方向、过期和遮挡，再做 D 组限幅修正。标定工具不得引入额外真值。ViSP 示例按 GPL 条款处理。 |
| [视觉与本体感觉推物](https://doi.org/10.3389/fnbot.2022.829437) · [precise_pushing](https://github.com/ubi-coro/precise_pushing) · [移动机械臂约束强化学习](https://doi.org/10.1109/ICRA55743.2025.11128166)（题录） | 可参考低维与视觉观测隔离。以目标点为主的奖励可能掩盖中途断触，RL 暂作独立备选，不增加正式比较组。 |

## 证据边界与复查

检索组合包括 planar/stable pushing、line/two-point contact、mobile manipulator pushing、force feedback、pusher slider MPC、Push-T flow matching、visual servo 和 action chunk latency。用 OpenAlex 探索题录，Crossref 核 DOI，arXiv、实验室主页与 GitHub 查原文和实现，按 DOI 或标题归并。剔除与机械推物无关的同名结果和补充视频。默认共享 OpenAlex 邮箱额度曾耗尽，改以独立 Crossref 和 arXiv 检索补查。本文是面向项目决策的选读，未作全量系统综述。

不解封 W4、584 或 590–597，不重复 W7，不动默认控制、模型和实机。T5 仍按原半径、90°、18 s、0.9 s 静置及原有门槛单独验收。复验时把工具版本、源码提交和许可与实验记录一起固定。
