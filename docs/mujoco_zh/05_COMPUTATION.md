# MuJoCo 计算原理

本文按 MuJoCo **3.3.6** 官方 `Computation` 编写中文技术参考，覆盖软接触的动机、广义坐标动力学、执行器、被动力、积分与状态、约束模型、凸优化求解器、碰撞检测、计算流水线和导数。它是保留主要公式与实现契约的译编，不是逐句全译；流体力补充等效惯性盒和几何体椭球两种模型。图表、文献和完整推导可沿官方链接查阅。[官方 Computation](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html) · [3.3.6 源文](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/computation/index.rst) · [Apache 2.0](LICENSE)

建模与参数说明见 [MJCF 建模](01_MODELING.md) 和 [XML 属性参考](02_XML_REFERENCE.md)。核心标识符沿用英文。本文以 \(n_q\)、\(n_v\)、\(n_c\) 分别表示位置坐标数、速度自由度数和当前标量约束数，避免把位置维度与约束维度混淆。

## 1. 为什么采用软接触

MuJoCo 的接触模型定义在连续时间的力与加速度上，再由积分器推进状态。它通过凸优化处理柔顺约束，并允许一定变形。模型没有把严格互补性当作所有摩擦接触必须满足的条件，因此法向分离速度和法向接触力可以同时为正，摩擦也不必严格满足硬接触模型中的最大耗散条件。对于已经压入软表面、随后正在回弹的物体，这种行为有物理含义。

无摩擦时，相关凸二次规划的 KKT 条件可与 LCP 对应；存在摩擦时，两类模型会有不同结果。这里应将它们看作对真实材料的不同近似，而不是把软模型视为求解硬接触 LCP 时的数值误差。柔顺参数需要根据材料和任务选择，凸性也不代表任意病态模型都能在少量迭代内准确求解。

这种设计还有两个后果：

- 动力学可在连续时间表达，便于控制、积分和轨迹优化；硬接触 Coulomb 摩擦在连续时间下可能遇到不适定性。
- 给定位置、速度、加速度后，软约束的逆动力学有唯一解，并可按概念约束分别解析计算。硬接触极限下，这种唯一性一般不再成立。

主要理论来源是 E. Todorov（2014）的 *Analytically-invertible dynamics with contacts and constraints: Theory and implementation in MuJoCo*；官方章末还列出相关研究。[原文引言与参考文献](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#references)

## 2. 广义坐标动力学

### 2.1 量、维度与数组

| 数学量 | 维度 | 含义与字段 |
|---|---|---|
| \(q\) | \(n_q\) | 广义位置，`qpos`；`MjModel.nq` 是其长度 |
| \(v\) | \(n_v\) | 广义速度，`qvel`；`MjModel.nv` 是其长度 |
| \(\dot v\) | \(n_v\) | 广义加速度，`qacc` |
| \(M(q)\) | \(n_v\times n_v\) | 广义惯性矩阵，`qM` 以内部稀疏格式存储 |
| \(c(q,v)\) | \(n_v\) | Coriolis、离心和重力偏置力，`qfrc_bias` |
| \(\tau\) | \(n_v\) | 被动力、执行器力与用户外力的广义合力 |
| \(J(q)\) | \(n_c\times n_v\) | 约束 Jacobian，`efc_J`，可为稠密或稀疏布局 |
| \(r(q)\) | \(n_c\) | 约束位置残差，`efc_pos` |
| \(f\) | \(n_c\) | 约束坐标中的力，`efc_force` |

`MjData.nefc` 是 \(n_c\)，不是 `ncon`；一个摩擦接触可产生多行约束。模型自由度顺序在编译时确定，活动约束则会随运行时接触、限位及启用状态变化。不要长期缓存某个接触在 `efc_*` 中的行号。

ball joint 用四元数表示姿态，位置有 4 个分量、速度有 3 个分量；free joint 则分别为 7 和 6。所以一般不能直接写 `qpos += h*qvel`，也不能用两个 `qpos` 直接相减得到 `qvel`。姿态空间是 \(SO(3)\)，单位四元数是其双覆盖表示；角速度属于三维切空间。位置差分与积分分别使用 `mj_differentiatePos`、`mj_integratePos`。

### 2.2 运动方程与求解

连续时间运动方程为

\[
M\dot v+c=\tau+J^T f.
\]

\(Jv\) 将广义速度映射到约束速度；\(J^Tf\) 将约束力映射回广义力，即 `qfrc_constraint`。于是

\[
\dot v=M^{-1}(\tau+J^Tf-c),\qquad
\tau=M\dot v+c-J^Tf.
\]

用户笛卡尔外力 `xfrc_applied` 也会转换为广义力；因此 \(\tau\) 不能只理解成 `qfrc_applied`，也不能只理解成执行器输出。

MuJoCo 先做正运动学，再用 Recursive Newton–Euler（RNE，令加速度为零）求偏置力，用 Composite Rigid-Body（CRB）算法构造 \(M\)，并做保持树结构稀疏性的 \(L^TDL\) 分解。实现中需要 \(M^{-1}x\) 时通常做回代，不显式计算矩阵逆。相关空间量在世界方向、以各运动学子树质心为原点的坐标系中计算，以兼顾碰撞检测与浮点精度。

## 3. 执行器与被动力

### 3.1 传动、激活与输出力

每个执行器是单输入单输出（SISO）单元。控制 \(u_i\) 位于 `ctrl`，标量输出力 \(p_i\) 位于 `actuator_force`；有内部激活状态的执行器还使用 `act` 中的 \(w_i\)。

传动定义标量长度 \(l_i(q)\) 及力臂向量 \(\nabla l_i\)，把输出力映射为广义力：

\[
qfrc\_actuator=\sum_i \nabla l_i(q)\,p_i.
\]

可用的传动目标有 `joint`、`jointinparent`、`tendon`、`slider-crank`、`site` 和 `body`。`jointinparent` 对 ball/free joint 在父坐标系衡量转动；`body` 用于 adhesion；没有 `refsite` 的 `site` 传动可表示随 site 方向变化的喷流或推进器，此时长度固定为零。有 `refsite` 时，可用两个 site 的相对位姿投影定义长度，并结合位置伺服实现特定方向的笛卡尔控制。力臂与 `gear` 的具体约定需查 XML Reference，不能把所有传动都当作一个标量关节角。

内部激活动力学包括

\[
\begin{aligned}
\texttt{integrator}:&\quad \dot w_i=u_i,\\
\texttt{filter},\ \texttt{filterexact}:&\quad \dot w_i=(u_i-w_i)/t_i.
\end{aligned}
\]

`muscle` 使用肌肉激活动力学；`user` 通过 `mjcb_act_dyn` 自定义；`none` 不创建激活状态。`filterexact` 在一步中使用解析更新

\[
w_i(t+h)=w_i(t)+(u_i-w_i(t))(1-e^{-h/t_i}),
\]

其中这一步的 \(u_i\) 视为常量。它避免普通 Euler 滤波对步长与时间常数的稳定性限制。`actearly="true"` 用下一步激活值计算当前执行器力，减少一拍延迟。

常见的仿射力生成形式为

\[
p_i=a_i(w_i\ \text{或}\ u_i)+b_{0i}+b_{1i}l_i+b_{2i}\dot l_i.
\]

增益、偏置由 `actuator_gainprm`、`actuator_biasprm` 等设置，也可通过 `mjcb_act_gain` 和 `mjcb_act_bias` 自定义。`ctrl` 的物理含义取决于执行器：可能是力命令、位置目标、速度目标或激活命令，不能一律解释为力矩。

### 3.2 被动力

`qfrc_passive` 包含关节和肌腱的弹簧阻尼、`gravcomp` 重力补偿及周围介质的流体力。这些量依赖位置、速度，在正逆动力学中都是已知输入。`mjcb_passive` 可添加用户力，只要遵守相应计算依赖即可；用户回调加入的力不一定满足物理上的能量被动性。

### 流体力

MuJoCo 提供两种不为流体增加状态变量的经验模型。`option/density` 控制密度相关的项，`option/viscosity` 控制黏性项，`option/wind` 为世界坐标下介质速度。模型按刚体相对于介质的速度计算作用力。对速度相关项，`implicit` 和 `implicitfast` 可利用解析导数提高积分稳定性。 [官方流体力](https://mujoco.readthedocs.io/en/3.3.6/computation/fluid.html)

**等效惯性盒**在刚体主惯性帧计算。质量为 $m$、惯量对角元为 $I_{ii}$ 时，沿轴 $i$ 的等效半边长为 $r_i=\sqrt{3(I_{jj}+I_{kk}-I_{ii})/(2m)}$，其中 $i,j,k$ 循环取三个坐标轴。以局部相对线速度 $v_i$ 和角速度 $\omega_i$ 计算二次阻力与阻力矩。黏性项使用平均半径 $r_{\mathrm{eq}}=(r_x+r_y+r_z)/3$ 的等效球。令 $\rho$ 为密度、$\beta$ 为动力黏度，则

$$
\begin{aligned}
f_{D,i} &=-2\rho r_jr_k|v_i|v_i,
& g_{D,i} &=-\tfrac{1}{2}\rho r_i(r_j^4+r_k^4)|\omega_i|\omega_i,\\
f_{V,i} &=-6\pi\beta r_{\mathrm{eq}}v_i,
& g_{V,i} &=-8\pi\beta r_{\mathrm{eq}}^3\omega_i .
\end{aligned}
$$

流体对刚体的净力是两类力之和，力矩同理。黏度可独立于密度配置。

**几何体椭球**由 `geom/fluidshape="ellipsoid"` 启用，并停用该刚体的等效惯性盒模型。它按几何体的椭球近似增加附加质量、阻力、Magnus 升力、Kutta 升力和黏性阻力。总力包含五项，总力矩包含附加质量、阻力和黏性三项。`fluidcoef` 五个系数依次调节钝体阻力、细长体阻力、角阻力、Kutta 升力和 Magnus 升力，默认值为 `0.5 0.25 1.5 1 1`。附加质量由椭球半轴和介质密度确定，没有独立缩放系数。 [椭球模型与推导](https://mujoco.readthedocs.io/en/3.3.6/computation/fluid.html#ellipsoid-model)

## 4. 数值积分

### 4.1 半隐式与速度隐式

时间步长为 `opt.timestep`，记作 \(h\)。教学中常见的显式 Euler 用旧速度更新位置；MuJoCo 的 `Euler` 基于半隐式形式，先更新速度，再用新速度更新位置：

\[
v_{t+h}=v_t+h a_t,\qquad q_{t+h}=q_t\oplus(hv_{t+h}).
\]

符号 \(\oplus\) 表示包含四元数处理的位置积分，不是数组逐项相加。

速度隐式算法针对 \(a(v)\) 做一次 Newton 线性化。在固定当前位置下，定义净力速度导数 \(D\)，有

\[
\frac{\partial a}{\partial v}=M^{-1}D,\qquad
\widehat M=M-hD,\qquad
v_{t+h}=v_t+h\widehat M^{-1}Ma(v_t).
\]

实际三种单步积分器通过采用不同的 \(D\) 实现这一步；它们不是对未来完整状态进行收敛迭代的全隐式求解器。

| `integrator` | 3.3.6 的处理与适用边界 |
|---|---|
| `Euler` | \(D\) 只包含关节阻尼导数；默认对关节阻尼隐式处理。无阻尼或禁用 `eulerdamp` 后退化为半隐式更新 |
| `implicit` | 包含除约束力外各力的速度导数，且限制为与 \(M\) 相同的稀疏模式；跨运动学分支肌腱阻尼中的部分耦合因此不纳入。非对称矩阵使用 LU 分解 |
| `implicitfast` | 在 `implicit` 基础上省去 RNE 的 Coriolis/离心项导数，并对 \(D\) 对称化；可用更快的 Cholesky 类分解，官方推荐用于多数模型 |
| `RK4` | 固定步长四阶 Runge–Kutta，需多个中间状态的动力学求值；近似守恒、快速摆动等系统可更准确，但大阻尼等速度相关刚性问题可能更适合隐式处理 |

`implicit` 与 `implicitfast` 都不把约束力导数纳入上述 \(D\)，因此不能据名称认为刚性接触本身已经被完整隐式积分。对高速旋转、惯性不对称的自由物体，包含陀螺项导数的 `implicit` 可能更稳。

所有方法都受步长影响。缩小 \(h\) 通常改善稳定性和精度，但增加计算成本；积分器选择不能替代对惯量、接触参数和步长的检查。`RK4` 是多阶段的单步方法，不依赖多个历史时间步；官方源文将它称为 multi-step 时，应按这里的实际计算行为理解。

### 4.2 分步控制的限制

`mj_step1` 后可读取位置、速度相关量再设置控制，`mj_step2` 接续力与加速度计算并积分；该分步接口不执行 `RK4` 的多阶段控制求值。若控制器必须在 `RK4` 各内部阶段使用当前状态，应通过 `mjcb_control` 等完整动力学调用链提供控制，而不是把一次 `mj_step1`/`mj_step2` 当作 `mj_step` 的 RK4 等价物。

## 5. 状态、缓存与复现

| 状态集合 | 内容 |
|---|---|
| `mjSTATE_PHYSICS` | `qpos`、`qvel`、`act` |
| `mjSTATE_FULLPHYSICS` | 上述量加 `time`、`plugin_state` |
| `mjSTATE_USER` | `ctrl`、`qfrc_applied`、`xfrc_applied`、`mocap_pos`、`mocap_quat`、`eq_active`、`userdata` |
| warmstart | `qacc_warmstart`，用于约束求解器热启动 |
| `mjSTATE_INTEGRATION` | 上述全部集合的并集，即完整积分输入状态 |

`mj_getState`、`mj_setState` 按 `mjtState` 位掩码读写拼接向量；先用 `mj_stateSize` 分配对应空间。逆动力学还将 `qacc` 作为输入。`MjData` 整体还含各种导出量、求解器缓存和工作空间，其大小通常远大于积分状态；保存积分状态后重算导出量，可能比复制整个 `MjData` 更合适。

流水线是命令式的：改 `qpos` 不会自动更新 `xpos`、接触或传感器。需要调用 `mj_kinematics` 等相应阶段，或用 `mj_forward` 刷新完整动力学。`mj_step` 最后进行状态积分，因此返回时部分缓存仍对应积分前状态或本次过渡。需要当前状态的接触、Jacobian 或传感器时，应按用途刷新，不能混用两个时间层的数据。

严格复现还需要一致的模型、全部相关积分输入、warmstart 和外部回调状态。`qacc_warmstart` 对单步影响通常很小，但接触系统会放大微小差别。官方只保证同一版本、同一体系结构下的确定性；不保证跨版本或跨操作系统逐位一致。

## 6. 统一约束模型

活动约束按等式、friction loss、限位、接触的顺序组织；每类内部再按模型元素顺序排列。一个概念约束可贡献多行 \(J\)。`efc_*` 是统一约束空间的数据；限位在求解器中按无摩擦接触处理。

### 6.1 等式约束

等式用残差 \(r(q)=0\) 表达，Jacobian 是对广义切空间位移的导数。它可用于闭链和柔性连接，但树结构能够直接表示的关节不宜全部改用等式，因为求解器需要在数值上维持它们。

| 类型 | 标量残差数 | 含义 |
|---|---|---|
| `connect` | 3 | 两个 body 的局部锚点在世界坐标重合 |
| `weld` | 6 | 固定相对位置与姿态；姿态残差为 \(\sin(\theta/2)\hat a\)，接近 180° 时约束会变弱 |
| `joint` | 1 | 约束 hinge/slide 的位置，或按四次多项式耦合两个标量关节 |
| `tendon` | 1 | 对肌腱长度建立同类多项式耦合 |

例如以初始位置 \(x_0,y_0\) 为参考，关节耦合为

\[
y-y_0=\sum_{k=0}^{4}a_k(x-x_0)^k.
\]

3.3.6 源文仍列出历史 `distance` 条目，但明确说明其已在 2.2.2 删除；不可据此创建 3.3.6 的 distance equality。flex 相关等式及完整属性见同版 XML Reference，以上表格对应 Computation 的主要叙述范围。

### 6.2 Friction loss 与限位

`frictionloss` 是与载荷无关的干摩擦约束：限制可用于抵抗运动的力的绝对值。它能在运动开始前抵抗外力，因而不能简单改写为速度相关阻尼。其位置残差设为零，速度残差来自关节速度或肌腱长度变化率。关节可贡献 1、3 或 6 行，肌腱贡献 1 行。free joint 对平移和转动共用一个参数时，隐含单位不同，需要谨慎解释。

限位残差是当前位置或长度到边界的有符号距离：界内为正，边界为零，越界为负；小于 `margin` 时进入活动集合。这不同于直接平移 `range` 边界。过窄的范围和过大的 `margin` 可能让上下两侧同时活动；要固定一个自由度时优先考虑等式，而不是极窄限位。ball joint 的限位针对总转角，不是分别限制三个 Euler 角，其 `range` 第一项应为零。

### 6.3 接触坐标与维度

MuJoCo 使用点接触。接触坐标系的 **x 轴是法向**，y、z 为切向；这与许多可视化中 z 轴朝上的习惯不同。接触距离在分离时为正，穿透时为负。接触点位于两个表面沿法线之间的中点附近。

接触距离小于 `margin` 时可记录在 `contact` 数组；只有小于 `margin-gap` 时才生成接触力约束。所以 `ncon > 0` 不等于存在接触力，也不等于 `nefc > 0`。`gap` 可保留接近事件供用户计算而不产生力。

| `condim` | 可产生的物理分量 | elliptic 行数 | pyramidal 行数 |
|---|---|---:|---:|
| 1 | 法向力，无摩擦 | 1 | 1 |
| 3 | 法向力、两个滑动摩擦力 | 3 | 4 |
| 4 | 再加绕法向的扭转摩擦力矩 | 4 | 6 |
| 6 | 再加两个滚动摩擦力矩 | 6 | 10 |

不支持 `condim=2` 或 `5`，切向与滚动方向成对添加。滑动摩擦系数无量纲；扭转和滚动摩擦系数具有长度单位，不能当作相同含义的五个无量纲常数。geom 的三项 `friction` 分别代表滑动、扭转、滚动，接触 pair 可进一步分别指定两个滑动和两个滚动方向的系数。

## 7. 摩擦锥与凸优化

### 7.1 elliptic 与 pyramidal 的表示

对单个接触，令 \(n=\texttt{condim}>1\)，\(f_1\) 是法向力。elliptic 摩擦锥为

\[
\mathcal K=\left\{f\in\mathbb R^n:\ f_1\ge0,\quad
\sum_{i=2}^{n}\frac{f_i^2}{\mu_{i-1}^2}\le f_1^2\right\}.
\]

对正摩擦系数，它是缩放的二阶锥；圆锥是滑动两个方向系数相同的特例。上述表达默认参与的 \(\mu_i>0\)，不应用除零方式处理退化摩擦方向。

pyramidal 使用锥边基向量矩阵 \(E\) 和非负系数 \(\lambda\in\mathbb R^{2(n-1)}\) 表示物理接触 wrench：

\[
\lambda\ge0,\qquad \text{contact wrench}=E\lambda.
\]

每条边结合一个法向分量和一个带正负号的摩擦分量。非负系数不是独立的“法向力加切向力”，不能直接把 pyramidal 的 `efc_force` 片段解释成物理接触力。`mj_contactForce` 可输出指定接触的六维接触坐标系力/力矩。

若 \(S\) 把广义速度映射成两个 geom 在接触点的相对空间速度，则接触 Jacobian 为 \(E^TS\)。符号约定是接触力由第一个 geom 指向第二个，因此第一个 geom 的 Jacobian 带负号。elliptic 情况的 \(E\) 是相应物理分量的单位基。

`opt.cone` 选择锥型；`opt.solver` 选择算法，二者是不同选项。Newton、CG、PGS 都能处理两种锥。软接触下，elliptic 与 pyramidal 的惩罚函数不同，即使增加锥边也不一般收敛到同一软接触动力学；它们之间的差别不能只归因于几何多边形近似误差。

### 7.2 原始问题与约化问题

Gauss 最小约束原理将约束后的加速度看成最接近无约束加速度的解，距离以惯性矩阵为度量。MuJoCo 增加软变形变量与正对角正则项 \(R\)，并引入参考加速度 \(a_r\)。用 \(x\in\mathbb R^{n_v}\) 表示加速度、\(y\in\mathbb R^{n_c}\) 表示约束变形加速度，原始问题的结构为

\[
\min_{x,y}\ \frac12\|x-M^{-1}(\tau-c)\|_M^2+\Phi_R(y-a_r),
\]

\[
(Jx-y)_{\mathcal E}=0,\qquad
(Jx-y)_{\mathcal F}=0,\qquad
(Jx-y)_{\mathcal C}\in\mathcal K^*.
\]

其中 \(\|z\|_M^2=z^TMz\)，\(\mathcal E,\mathcal F,\mathcal C\) 分别是等式、friction loss、接触行集合，\(\mathcal K^*\) 是对偶锥。\(\Phi_R\) 对普通约束是按 \(R^{-1}\) 加权的二次惩罚；friction loss 使用 Huber 形式，使对偶变量受到有限力边界。这里统一采用带 \(1/2\) 的目标归一化，避免后续梯度公式出现额外的 2。

\(y\) 可以解析消元，得到关于加速度的无约束凸问题：

\[
\min_x\ \frac12\|x-M^{-1}(\tau-c)\|_M^2+s(Jx-a_r).
\]

\(s\) 是凸、连续一阶可微的软约束惩罚函数；pyramidal 情况是分片二次形式。按上述归一化，最优条件给出

\[
M\dot v+c=\tau-J^T\nabla s(J\dot v-a_r),\qquad
f=-\nabla s(J\dot v-a_r),
\]

\[
\frac{\partial\tau}{\partial\dot v}=M+J^TH[s]J.
\]

这些是固定当前约束结构和相应光滑分段下的关系；并不表示接触集合切换处的所有状态导数自动连续。

### 7.3 对偶问题与解析逆动力学

定义

\[
A=JM^{-1}J^T,\qquad
a_u=JM^{-1}(\tau-c)+\dot Jv.
\]

约束力是以下问题的唯一极小点：

\[
f=\operatorname*{arg\,min}_{\lambda\in\Omega}
\frac12\lambda^T(A+R)\lambda+\lambda^T(a_u-a_r).
\]

允许力集合 \(\Omega\) 对等式力不加边界，对 friction loss 施加 \(|\lambda_i|\le\eta_i\)，对接触施加摩擦锥条件。\(A\) 是半正定的，\(R\) 是正定的，因此目标严格凸。pyramidal 得到带区间/非负边界的二次规划；elliptic 得到带二阶锥约束的问题。实际求解受迭代数和容差限制，不能把理论唯一极小点当作每步都已精确求得的结果。

已知 \((q,v,\dot v)\) 时，令 \(a_c=J\dot v+\dot Jv\)，逆问题为

\[
f=\operatorname*{arg\,min}_{\lambda\in\Omega}
\frac12\lambda^TR\lambda+\lambda^T(a_c-a_r).
\]

两者满足 \(a_c=a_u+Af\)。逆问题去掉了耦合矩阵 \(A\)，且 \(R\) 的结构允许按概念约束解析求解，最后代入运动方程恢复广义力。elliptic 情况需要其对角正则量满足相应耦合，MuJoCo 会自动保证这一条件。\(\dot Jv\) 在相关加速度差中抵消，实现不必显式计算它；若自行重写这些公式，则必须保持一致的参考加速度约定。

`mj_inverse` 的主输出 `qfrc_inverse` 是外加与执行器所需的合广义力；已知被动力会在流水线中扣除。它不是 `ctrl`，也不是某个执行器的标量输出，不能直接复制到任意控制输入。

启用 `fwdinv` 后，`solver_fwdinv` 记录正逆动力学差异，帮助判断数值前向求解是否充分收敛。这是同一动力学模型内的一致性诊断，不是与真实机器人一致的实验验证。

### 7.4 算法、约束岛与参数

| 算法 | 所解形式 | 要点 |
|---|---|---|
| `Newton` | 约化原始问题 | 默认算法；使用解析二阶信息、Hessian Cholesky 分解与线搜索 |
| `CG` | 约化原始问题 | 非线性共轭梯度，采用 Polak–Ribière–Plus 更新及一维 Newton 线搜索 |
| `PGS` | 对偶问题 | 逐坐标/接触更新；elliptic 锥使用适配锥面的非正交方向及小型子问题，不能简化为逐分量截断 |

约束岛将没有约束力传播路径的运动学子树分组，使 \(J\) 呈块对角结构；各岛可独立收敛，也能避免对无约束自由度求解。在 3.3.6 中 PGS 不支持 islanding。是否加速取决于模型、岛数量和求解代价，不应仅凭启用选项推断性能。

阻抗 \(0<d_i<1\) 用来设置正则项：

\[
R_{ii}=\frac{1-d_i}{d_i}\widehat A_{ii},\qquad
a_{r,i}=-b_i(Jv)_i-k_i r_i.
\]

\(\widehat A_{ii}\) 来自编译器在初始构型下计算的惯性近似，不是每步精确计算的 \(A\) 对角元。只有在约束独立、近似恰好准确等条件下，才能写成直观插值

\[
a_{c,i}=d_i a_{r,i}+(1-d_i)a_{u,i}.
\]

因此 `solimp` 决定的阻抗不只是“弹簧刚度百分比”，`solref` 也不是直接施加在 geom 上的弹簧力。它们先决定约束参考响应和正则化，再通过整体优化产生力。`solref` 的正值时间常数/阻尼比格式与非正值直接刚度/阻尼格式，以及 `solimp` 的距离曲线详见 Modeling 和 XML Reference。有限时间步下不应将时间常数无条件调到极小；`refsafe` 默认保护也应结合实际步长理解。

## 8. 碰撞检测

### 8.1 候选生成与筛选

碰撞检测作用于 geom，先生成候选，再做窄相检查。候选来自 body 的宽相筛选和显式 `<contact><pair>`；宽相使用改进的 sweep-and-prune，中相使用每个 body 的 AABB/BVH。`exclude` 用于排除指定 body 对。

检查包括几何类型是否有对应碰撞函数、考虑 margin 的包围球测试，以及自动生成候选的拓扑与位掩码过滤。动态候选通常排除同一 body 和父子 body 的碰撞，world 父节点例外；无关节焊在一起的 body 也会被按一体考虑。显式 pair 可绕过自动生成路径中的后两类筛选规则，不能一概套用动态候选的过滤结论。

位掩码兼容条件是

```text
(contype1 & conaffinity2) || (contype2 & conaffinity1)
```

它是按位交集后取逻辑或，不要求两组数值完全相等。碰撞筛选、接触数组生成和接触力生成是三个不同环节，排查“看见接触但没有力”时应分别确认。

### 8.2 窄相、凸几何与多个接触点

原始形状使用相应的解析或专用碰撞器；没有专用算法的凸形状对由通用凸碰撞管线处理。3.3.6 默认的 `nativeccd` 使用 GJK/EPA，旧 `libccd` 管线使用 MPR，禁用 `nativeccd` 可切换到旧管线。这里的 CCD 是 **convex collision detection**，不是保证一个时间步内不穿透的 continuous collision detection。

普通 mesh 的碰撞使用凸包，显示则可保留非凸表面。非凸物体通常需要分解为同一 body 上的多个凸 geom；height field 的内部三棱柱处理和 SDF 插件是另有规则的例外。不能仅凭渲染出的凹槽判断物理碰撞也保留凹槽。

平面接触可能需要多个接触点，例如 box-plane 最多生成四点。`multiccd` 允许通用凸碰撞器生成多个点：旧管线通过小角度扰动后多次调用，native 管线分析接触表面避免完整重跑。但 3.3.6 的 native multiccd 不支持正 contact margin，遇到正 margin 会回退到旧式多点方法。准确距离查询 `mj_geomDistance` 更适合 native GJK 管线；旧 MPR 管线在距离不够小时可能不准确。

## 9. 仿真流水线

### 9.1 前向计算

官方将一步分成 25 个阶段；这里按计算依赖归组，保留对应入口。

| 阶段 | 内容与主要入口 |
|---|---|
| 输入检查 | `mj_checkPos`、`mj_checkVel`，检查无效或发散状态 |
| 位置相关 | `mj_kinematics`、`mj_comPos`、`mj_flex`、`mj_tendon`、`mj_makeM`、`mj_factorM` |
| 接触与约束结构 | `mj_collision`、`mj_makeConstraint`、约束岛、`mj_transmission`、`mj_projectConstraint` |
| 位置传感器/能量 | `mj_sensorPos`、`mj_energyPos`，按配置计算 |
| 速度相关 | `mj_fwdVelocity`、`mj_comVel`、`mj_passive`、`mj_sensorVel`、`mj_referenceConstraint`、`mj_rne` |
| 力与加速度 | `mj_fwdActuation`、`mj_fwdAcceleration`、`mj_fwdConstraint`、`mj_sensorAcc` |
| 检查与积分 | `mj_checkAcc`、可选 `mj_compareFwdInv`，再由 `mj_Euler`、`mj_implicit` 或 `mj_RungeKutta` 推进 |

`mj_forward` 完成动力学与相关导出量计算，但不推进时间；`mj_step` 还进行检查和积分。`mj_step1` 覆盖控制之前的位置/速度阶段，`mj_step2` 接续执行器、力、加速度与积分。禁用位和启用位可跳过或增加可选步骤，回调也可能改变计算输入。

流水线依赖有顺序：例如改位置后不能直接调用一个速度阶段并假定碰撞列表、惯性和 Jacobian 已更新。只有清楚哪些输入变化、哪些缓存仍有效时，才使用 `mj_forwardSkip` 或单独阶段来省去计算。

### 9.2 逆向计算

`mj_inverse` 从 `qpos`、`qvel`、`qacc` 与其他相关状态出发，计算运动学、惯性、接触与约束结构、被动力和参考加速度，再解析计算约束力，结合无约束逆动力学得到 `qfrc_inverse`。它不做前向约束迭代，也不推进时间。

若输入加速度来自离散速度差，不能默认它等于连续时间的 `qacc`。在非 `RK4` 下，`invdiscrete` 可启用与积分器对应的离散到连续加速度修正。使用时还应确认加速度的定义、时间对齐和输入数据是否与同一积分方式一致。

## 10. 导数

3.3.6 已用解析的平滑动力学速度导数实现隐式积分器，但不等于整个引擎已经提供全套解析状态 Jacobian。官方提供两类利用流水线复用的有限差分接口：

- `mjd_transitionFD`：离散一步 `mj_step` 的状态转移与控制 Jacobian。
- `mjd_inverseFD`：连续或离散逆动力学 `mj_inverse` 的相关 Jacobian。

它们会处理四元数、warmstart、控制限幅及无需重算的阶段，并支持前向和中心差分。具体矩阵尺寸与适用积分器按同版 API Reference 使用，不能将长度为 `nq` 的四元数位置向量当作欧氏状态直接扰动。

默认接触阻抗会使接触力起始处不光滑。令 `solimp` 的首项为零有助于平滑接触力起始，但不能保证接触点切换、碰撞几何退化、控制限幅和整个任务目标处处光滑。数值求导还受扰动尺度、求解器容差与接触活动集合变化影响。[官方 Derivatives](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#derivatives)

## 11. 最小检查示例

下面的脚本只需 MuJoCo 3.3.6 与 NumPy，无窗口、无数据下载。它验证 free joint 维度、矩阵运动方程，以及 `condim=3` 在两种摩擦锥下的不同约束行数；所有输出都在 `mj_forward` 后读取，不混用积分前后的缓存。

```python
import mujoco
import numpy as np

assert mujoco.__version__ == "3.3.6", mujoco.__version__
for cone, rows in (("elliptic", 3), ("pyramidal", 4)):
    model = mujoco.MjModel.from_xml_string(f"""
    <mujoco>
      <option cone="{cone}" solver="Newton" integrator="implicitfast"/>
      <worldbody>
        <geom type="plane" size="1 1 .1"/>
        <body pos="0 0 .09">
          <freejoint/>
          <geom type="sphere" size=".1" mass="1" condim="3"/>
        </body>
      </worldbody>
    </mujoco>
    """)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    assert (model.nq, model.nv) == (7, 6)
    assert data.ncon == 1 and data.nefc == rows

    # qM 不是二维稠密矩阵；使用官方函数展开。
    mass = np.empty((model.nv, model.nv))
    mujoco.mj_fullM(model, mass, data.qM)
    residual = (
        mass @ data.qacc + data.qfrc_bias
        - data.qfrc_passive - data.qfrc_actuator
        - data.qfrc_applied - data.qfrc_constraint
    )
    # 此例未设置 xfrc_applied；一般情形还需计入其广义映射。
    assert np.max(np.abs(residual)) < 1e-9
    wrench = np.zeros(6)
    mujoco.mj_contactForce(model, data, 0, wrench)
    print(cone, data.ncon, data.nefc, float(np.max(np.abs(residual))))
```

该模型故意将球初始放入平面 1 cm，目的是在一次 `mj_forward` 中建立确定的单接触，不是稳定性调参建议。此检查不能证明长期能量行为、所有求解器收敛性或真实材料参数准确性。

2026-11-18 在现有 WSL Ubuntu 24.04 的 MuJoCo 3.3.6 环境运行上述代码，通过全部断言，实际输出为：

```text
elliptic 1 3 0.0
pyramidal 1 4 0.0
```

四列依次是锥型、`ncon`、`nefc`、运动方程残差最大绝对值。运行已退出，没有创建窗口或后台进程。

## 覆盖与验证边界

正文对应官方主章的 Introduction、Soft contact model、General framework、Constraint model、Constraint solver、Collision detection、Simulation pipeline、Derivatives，并提供参考文献入口。长篇研究动机、原图及证明细节作了压缩；流体力小节保留惯性盒公式和椭球模型的参数及作用项。

公式采用标准 LaTeX，并明确区分 `nq`、`nv`、`nefc`、物理接触维度和 pyramidal 基系数维度。最小示例已按上述环境实跑；本文未对所有积分器、流体模型或所有约束类型逐一做数值实验，理论说明不能替代具体模型的接触、精度、性能或真实硬件验证。
