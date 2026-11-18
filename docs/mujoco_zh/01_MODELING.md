# MuJoCo 3.3.6 建模

本项目依据 Google DeepMind 的 MuJoCo 3.3.6 文档进行中文译编。章节按原文组织，长案例和配图通过官方章节链接查阅。示例中的 XML 标签、属性和 API 名称沿用原文。上游以 Apache 2.0 许可发布。 [官方 Modeling](https://mujoco.readthedocs.io/en/3.3.6/modeling.html) · [3.3.6 源文档](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/modeling.rst) · [Apache 2.0](LICENSE) · [中文概述](00_OVERVIEW.md)

## 简介

MuJoCo 可以加载原生 MJCF 和 URDF。MJCF 能描述从简单摆到含闭链、接触和执行器的完整机器人系统。建模时可以先写出最小结构，再借助默认类逐步补充属性，并通过仿真选项调整计算管线。许多模型数据会在编译时推断或生成，因此 MJCF 同时具备声明式模型格式和编译式语言的一些特点。具体标签、类型和默认值见同版 XML Reference。 [建模简介](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#introduction) · [XML Reference](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html)

### 加载模型

C API 使用 `mj_loadXML` 读取 MJCF 或 URDF。MuJoCo 用 TinyXML 将 XML 解析为 DOM，再按根元素选择格式。MJCF 的根元素是 `<mujoco>`，URDF 是 `<robot>`。文件扩展名不参与格式判断。DOM 转换成高层 `mjSpec`，再编译成低层 `mjModel`。用 `mj_loadModel` 加载二进制 MJB 可直接得到低层模型，MJB 的磁盘格式由引擎管理。Python 中对应的模型类是 `MjSpec` 和 `MjModel`。 [加载模型](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#loading-models)

### 编译模型

无论 `mjSpec` 来自 XML 还是程序化构建，编译流程相同。解析器按模式检查元素、属性和层次，编译器继续检查模型语义，并对编译结果执行一个仿真步以发现运行时错误。错误通常会指明相关元素或源位置。大网格和需要内部仿真计算的执行器长度区间可能增加加载时间。建模期间可以在 `simulate` 示例程序中用 `Ctrl+L` 重新加载当前模型。 [编译模型](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#compiling-models)

### 保存模型

`mj_saveModel` 将编译后的模型保存为自包含 MJB。原来通过 XML 引入的网格、高度场和纹理等资产，此时已经纳入模型，加载 MJB 时无需再逐个读取源文件。编辑和共享源模型时，宜保留 XML 与资产。

`mj_saveLastXML` 可写出最近加载并编译的 XML 模型，并回填该模型中可同步的实数参数改动。导出结果使用局部坐标和显式惯性等规范化表示，重新编译在文本数值精度范围内可复现模型，原来的文件布局和默认类组织可能有所变化。 [保存模型](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#saving-models)

### 编辑模型

MuJoCo 从 3.2 起提供 `mjSpec` API。Python 可在 `MjSpec` 上修改结构，然后编译得到 `MjModel`。 [模型编辑](https://mujoco.readthedocs.io/en/3.3.6/programming/modeledit.html)

## MJCF 建模机制

### 运动学树

`<worldbody>` 是静止的世界体。MJCF 用嵌套的 `<body>` 表达父子关系。URDF 则用 joint 引用父、子 link 来连接树。MJCF 中，`<body>` 内的 `<joint>` 为这个刚体与父体之间定义自由度。无 `<joint>` 时，两者之间固定。同一 `<body>` 可包含多个基础关节，按声明顺序合成运动，无需为了组合关节引入虚拟体。例如，两个相互垂直的 `slide` 加一个垂直于运动平面的 `hinge`，可给同一刚体三个平面自由度。

`<geom>`、`<site>`、`<camera>`、`<light>` 和关节的局部位置随所属刚体运动。`<geom>` 用于碰撞和可视化，也可在编译时贡献质量与惯性。`<site>` 适合作为测量或挂载的坐标标记，本身不参与碰撞和质量推断。跨体的约束、执行器、传感器、腱等通常在树外的相应顶层区块定义，再用名称引用元素。 [运动学树](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#kinematic-tree) · [模型元素概述](00_OVERVIEW.md)

下面的独立 MJCF 示例同时展示平面自由度、固定子体、默认类及按名称引用。

```xml
<mujoco model="planar_platform">
  <option timestep="0.002" gravity="0 0 0"/>
  <default>
    <geom rgba="1 0 0 1"/>
    <default class="platform">
      <geom rgba="0 1 0 1"/>
    </default>
  </default>
  <worldbody>
    <!-- 平台使用两个平移自由度和一个转动自由度。 -->
    <body name="platform" childclass="platform">
      <joint name="x" type="slide" axis="1 0 0"/>
      <joint name="y" type="slide" axis="0 1 0"/>
      <joint name="yaw" type="hinge" axis="0 0 1"/>
      <geom name="deck" type="box" size="0.2 0.1 0.03" mass="1"/>
      <!-- 子体没有关节，随平台运动。 -->
      <body name="fixture" pos="0 0 0.05">
        <geom name="blue" type="sphere" size="0.02" mass="0.01" rgba="0 0 1 1"/>
        <geom name="red" type="cylinder" size="0.01 0.02" mass="0.01"
              class="main" pos="0.05 0 0"/>
        <site name="marker"/>
      </body>
    </body>
  </worldbody>
  <actuator>
    <!-- 树外的执行器引用具名关节。 -->
    <motor name="drive_x" joint="x"/>
  </actuator>
</mujoco>
```

### 默认设置

每个 `<default>` 类保存一组用于初始化元素的模板。嵌套类继承父类已有值，再覆盖本类显式写出的属性。顶层类从 MuJoCo 内置默认值开始，省略类名时为 `main`。元素本身的显式属性优先。其余属性按以下顺序查找模板：

1. 元素的显式 `class`。
2. 最近祖先 `<body>` 上设置的 `childclass`。
3. 顶层默认类。

例中的 `deck` 继承 `platform` 类，呈绿色。`blue` 显式设为蓝色。`red` 显式选择 `main`，呈红色。默认类中定义的是模板，只有在树或相应区块中创建的实际元素才会进入模型。

有些属性可处于特殊的「未定义」状态。例如，编译器可从附着 `<geom>` 的形状和质量推断缺省的刚体惯性。XML 没有将已继承的值改回未定义的写法，若需要自动推断，应让活动默认类中的相应属性保持未定义。执行器快捷标签对同一个默认模板的写入方式见后文。 [默认设置](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#default-settings)

### 坐标系

`<body>` 的位姿相对于其父体。刚体里的 `<geom>`、`<site>`、`<camera>` 和 `<light>` 等，以该刚体为参照。关节的位置和轴也在所属刚体的局部坐标中定义。空间框架的 `pos` 是三元实数向量，默认值为 `0 0 0`。MJCF 的 `compiler/angle` 默认是 `degree`，可设为 `radian`。编译后的模型一律使用弧度，URDF 输入固定使用弧度。 [坐标系](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#coordinate-frames) · [compiler/angle](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler-angle)

#### 框架朝向

MuJoCo 使用右手坐标系。设绕单位轴 $\mathbf{u}=(u_x,u_y,u_z)$ 旋转角 $a$，对应的四元数按标量在前的顺序写成

$$
q=\left(\cos\frac{a}{2},\;\sin\frac{a}{2}\,\mathbf{u}\right).
$$

同一框架最多显式指定下表中的一种表示。省略全部朝向属性时采用单位四元数，编译后统一保存为归一化四元数。

| 属性 | 类型及默认值 | 含义 |
| --- | --- | --- |
| `quat` | 实数 4 元组，默认 `1 0 0 0` | 顺序为 $(w,x,y,z)$ |
| `axisangle` | 实数 4 元组，可选 | 前三项给出非零旋转轴，末项为旋转角，遵守 `compiler/angle` |
| `euler` | 实数 3 元组，可选 | 三个轴旋转角依照全局 `compiler/eulerseq` 解释 |
| `xyaxes` | 实数 6 元组，可选 | 两个三元组分别给出局部 X、Y 轴。编译器将它们正交化，Z 轴由叉积确定 |
| `zaxis` | 实数 3 元组，可选 | 采用将 $(0,0,1)$ 转到指定方向的最小旋转，由此确定其余轴 |

[框架朝向](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#frame-orientations)

### 约束求解器参数

有约束的 MJCF 元素通常通过 `solimp` 和 `solref` 设置约束响应。设 $v$ 为约束空间速度，$r$ 为约束残差，$a_u$ 为对应的无约束加速度，$a_c$ 为求解所得加速度。参考加速度为 $a_r=-bv-kr$，其中 $b$ 是阻尼参数，$k$ 是刚度参数。单个标量约束的近似关系为

$$
a_c+d(bv+kr)=(1-d)a_u.
$$

阻抗 $d$ 控制约束产生力的能力。有效阻尼和刚度都受到 $d$ 调制。由 `solimp` 设定 $d$，由 `solref` 设定参考运动，约束激活状态和残差由引擎逐步计算。 [求解器参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#solver-parameters)

#### 阻抗 `solimp`

`solimp` 是实数 5 元组，默认值为 `0.9 0.95 0.001 0.5 2`，依次是 $d_0$、$d_{\mathrm{width}}$、$\mathrm{width}$、$\mathrm{midpoint}$ 和 $\mathrm{power}$。在 $|r|$ 从零增加到 $\mathrm{width}$ 时，$d(r)$ 从 $d_0$ 平滑过渡到 $d_{\mathrm{width}}$。`midpoint` 表示相对于宽度的拐点位置，`power` 控制样条形状，至少为 1，取 1 时曲线为线性。引擎将实际阻抗限幅到 $[0.0001,0.9999]$。

等式约束的 $r$ 是等式残差。限位、椭圆摩擦锥的法向和棱锥摩擦锥的各方向使用距离相对于激活门槛的残差。以接触为例，门槛为 `margin - gap`，低于门槛才激活接触约束。无位移残差的 `frictionloss` 和椭圆锥切向摩擦使用 $r=0$，因此只有 $d(0)$ 生效。需要在接触或限位切入时获得平滑响应时，官方建议将配置值 `solimp[0]` 设为 0，并考虑动态接触的混合规则和求导条件。 [阻抗与曲线](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#impedance)

#### 参考加速度 `solref`

`solref` 是实数 2 元组，默认值为 `0.02 1`。两项为正时，分别是时间常数 $\tau$（`timeconst`）和阻尼比 $\zeta$（`dampratio`）。通常以 $\zeta=1$ 为临界阻尼起点。时间常数越大，纠正残差越慢。启用默认的 `refsafe` 时，引擎将有效时间常数下限设为物理步长的两倍。正值格式的参数换算为

$$
b=\frac{2}{d_{\mathrm{width}}\tau},
\qquad
k=\frac{d(r)}{d_{\mathrm{width}}^2\tau^2\zeta^2}.
$$

直接格式以非正数给出 $(-\mathrm{stiffness},-\mathrm{damping})$，换算为

$$
b=\frac{\mathrm{damping}}{d_{\mathrm{width}}},
\qquad
k=\frac{\mathrm{stiffness}\,d(r)}{d_{\mathrm{width}}^2}.
$$

当 $d(r)=d$ 为常数且约束达到静止平衡，上式给出的有符号残差在正值格式和直接格式下分别为 $r=a_u(1-d)\tau^2\zeta^2$ 和 $r=a_u(1-d)/\mathrm{stiffness}$，后者要求刚度非零。无位置残差的摩擦维度按一阶速度响应处理，正值格式的阻尼比和直接格式的刚度对该维度不起作用。 [参考加速度](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#reference)

### 接触参数

用 `<contact>` 下的 `<pair>` 显式指定一对 `<geom>` 时，接触参数直接取自该 `<pair>`。动态生成的接触，由两侧 `<geom>` 的参数按下表合成。

| 参数 | 动态接触的取值规则 |
| --- | --- |
| `condim` | 不同 `priority` 时取优先级较高一方，相同则取最大值 |
| `friction` | 不同 `priority` 时取优先级较高一方，相同则对各分量分别取最大值 |
| `margin`、`gap` | 分别取两侧最大值，与 `priority` 无关 |
| `solref`、`solimp` | 不同 `priority` 时取优先级较高一方，相同则按 `solmix` 比例逐项加权。若相同优先级且任一 `solref` 采用直接格式，则只有 `solref` 改为逐项取最小，`solimp` 仍按权重混合 |

接触中的五项摩擦参数依次是两个切向系数、一个扭转系数和两个滚动系数，实际使用的维度取决于 `condim`。普通 `<geom>` 只给出切向、扭转、滚动三项，切向和滚动系数分别复制到两个方向。需要各向异性摩擦时可定义显式 `<pair>`，以便分别指定接触平面两个轴的系数。同优先级的求解参数通常用 $w_1=s_1/(s_1+s_2)$ 和 $w_2=1-w_1$ 混合，$s_i$ 是对应 `solmix`。3.3.6 实现会保护接近零的权重，双方都接近零时等权。

[接触参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#contact-parameters) · [3.3.6 接触混合实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_collision_driver.c#L1288)

### 接触参数覆盖

启用了 `option/flag/override` 后，可以在运行时用 `o_margin`、`o_solref`、`o_solimp` 和 `o_friction` 覆盖接触参数，关闭后恢复模型原值。它只作用于接触。优化初期可以用较大的接触距离提供渐进调整所需的梯度，再逐渐收回到目标模型的设置。 [接触覆盖](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#contact-override) · [覆盖选项](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option)

### 用户参数

带 `user` 属性的模型元素可以存放应用自定义的实数数组。以 `<geom>` 为例，`<size nuser_geom="5"/>` 为每个几何体分配 5 个槽位，缺省值为 0。`nuser_XXX` 默认是 `-1`，指示编译器采用同类元素中最长的 `user` 长度。这类数据供应用使用，引擎不会将它们纳入物理计算。

用户回调也可以消费内置的定长参数。例如，`<general dyntype="user">` 使用 `mjcb_act_dyn` 计算执行器激活动态，回调可以自行解释 `dynprm`，其长度仍由 API 定义。使用 `<custom>` 可保存模型级的数值、文本或对象元组。随仿真改变的应用数据可保存在 `mjData.userdata`，其长度由 `<size>` 的 `nuserdata` 决定。 [用户参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#user-parameters)

### 求解器设置

MuJoCo 通过数值优化计算约束力和受约束的加速度。在 MJCF 的 `<option>` 中可选择 `CG`、`Newton` 或 `PGS`，并配置摩擦锥模型、约束雅可比矩阵的存储方式、最大迭代次数和提前终止的容差。三种算法均支持棱锥与椭圆摩擦锥，以及稠密与稀疏雅可比矩阵。将 `noslip_iterations` 设为正数可启用求解后的防滑处理。交互查看器 `simulate` 的性能分析器可查看各项计算的耗时和逐次迭代统计。 [官方建模指南](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#solver-settings) · [MJCF option](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option)

- **雅可比矩阵**。小模型通常用稠密矩阵，大模型通常用稀疏矩阵。默认的 `jacobian="auto"` 在自由度不超过 60 时选择稠密矩阵，超过 60 时选择稀疏矩阵。实际切换时机也取决于活动约束的数量，而这个数量随模型与运动状态变化。
- **摩擦锥**。`cone="pyramidal"` 为默认值。改用 `elliptic` 会改变求解的优化问题，其摩擦模型更接近实际接触。棱锥摩擦锥在部分场景中更快。若要抑制滑移，官方指南建议尝试椭圆摩擦锥、较大的 `impratio`、`Newton` 和很小的容差。滑移仍明显时，可再启用 Noslip。
- **`Newton`**。适合多数模型。在全局最小值附近二次收敛，官方经验通常约 5 次迭代，超过 20 次的情况很少。可试用 `1e-10` 一类严格容差。大型模型使用椭圆摩擦锥且有大量滑动接触时，Hessian 分解可能需要频繁更新。模型元素的排序也可能使分解产生更多非零项。可在性能分析器中查看分解后的非零项数量。
- **`CG`**。通常线性收敛，高精度下往往比 `Newton` 需要更多迭代，但每次迭代较轻，不受 Hessian 分解填充或椭圆摩擦锥带来的分解复杂度影响。若 `Newton` 在模型上过慢，可比较 `CG`。
- **`PGS`**。自由度多于约束、且可接受较低精度时较适用。前几次迭代通常推进较快，后续常呈次线性收敛。质量比悬殊等因素导致问题病态时，收敛往往较慢。逐项更新可能破坏本应对称的结果。相比之下，`CG` 和 `Newton` 同时更新变量，可以保持对称。
- **Noslip**。主求解器更新全部未知量。Noslip 使用修改后的 `PGS`，在主求解后只更新摩擦维度上的约束力，并忽略约束正则化，从而缓解软约束模型带来的漂移和滑移。这是经验性的后处理，级联过程没有统一的优化目标。多个接触复杂耦合时曾出现不稳定。
- **准备开销**。`PGS` 需要计算约束空间的逆惯量，`Newton` 需要完成初次 Hessian 分解并承担后续更新的开销。`CG` 无这两项准备开销。启用 Noslip 即使使用 `CG` 或 `Newton` 作为主求解器，也要支付 `PGS` 的准备开销。主求解器同时为 `PGS` 时，两者共用一次准备计算。 [官方调参说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#solver-settings)

### 执行器

MuJoCo 将执行器拆为传动、激活动力学和力生成三个部分，各部分可独立指定。传动决定执行器作用于模型的位置和力臂，激活动力学决定内部状态随控制输入的演化，力生成部分计算执行器输出。 [官方执行器建模](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#actuators) · [执行器计算模型](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#actuation-model)

#### 按组禁用

为执行器指定 `group` 后，可在 `option/actuatorgroupdisable` 中列出默认禁用的组，也可在运行时通过整数位掩码 `mjModel.opt.disableactuator`（C 结构字段 `mjOption.disableactuator`）切换。位 $i$ 对应组 $i$，可禁用的组编号为 0 到 30。可以在同一套运动学树上为扭矩控制和位置控制各定义一组执行器，通过位掩码选择所需控制模式。关闭一组后，相应的 `mjData.ctrl` 值会被忽略，执行器不产生力，有状态执行器的激活状态也不积分。总数 `mjModel.nu` 和执行器索引保持不变，应用程序仍按原索引组织控制向量。 [官方分组示例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#group-disable) · [禁用组选项](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-actuatorgroupdisable)

#### 快捷元素

`general` 公开通用执行器的全部参数。MJCF 的 `motor`、`position`、`velocity`、`intvelocity`、`damper`、`cylinder`、`muscle` 和 `adhesion` 是快捷元素。编译时它们仍生成通用执行器，只是预设部分属性，并以合适的名称暴露参数。例如 `position` 的 `kp` 表示位置伺服的增益。解析器会同步调整通用执行器的增益和偏置参数实现该伺服。将编译后的模型保存为 MJCF 时，各类执行器都写为 `general`。

每个默认类只有一个通用执行器的默认模板。在同一个默认类中依次写 `position` 和 `velocity` 时，后者会重新设置模板中的执行器参数。写 `general` 时只更新显式指定的字段。实际执行器也会继承当前默认模板，因而在 `position` 默认类下创建属性不全的 `general` 时，省略项可能仍是位置伺服参数。默认类和实际元素可使用同一种快捷元素。模型中需要多类执行器时，可为各类型设立不同的默认类，或为执行器显式给出全部所需属性。 [官方快捷元素说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#shortcuts) · [通用执行器参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#actuator-general)

#### 力限幅

限制可叠加，设在哪里取决于控制输入、执行器输出和传动后的广义力中哪一个需要符合物理上限。对应限制开关设为 `true` 时生效。开关为 `auto` 且 `compiler/autolimits` 已启用时，显式设置范围即可启用限制。

| 作用位置 | MJCF 属性与开关 | 行为 |
| --- | --- | --- |
| 执行器控制输入 | `ctrlrange`、`ctrllimited` | 简单 `motor` 的标量输出等于受限的控制输入。对于位置伺服，控制输入是位置目标，可用该范围约束目标。全局 `option/flag/clampctrl` 允许禁用这一级限制。 |
| 执行器标量输出 | `forcerange`、`forcelimited` | 在传动映射之前限制单个执行器产生的力。例如位置伺服可同时限制目标位置和其输出力。 |
| 关节输入 | `joint/actuatorfrcrange`、`actuatorfrclimited` | 在传动映射后，对同一标量关节收到的执行器广义力总和限幅。对 `hinge` 限制转矩，对 `slide` 限制沿轴的力。 |
| 肌腱输入 | `tendon/actuatorfrcrange`、`actuatorfrclimited` | 对同一肌腱收到的执行器力总和限幅。范围的下界须非正，上界须非负。 |

传动为单位比例的一对一映射时，可以用等效的关节输入或执行器输出范围。传动含比例系数时，需要按力臂和方向换算。多个执行器共同作用于一个关节，或一个执行器经传动作用于多个关节时，可以按真实关节电机的限制约束各关节。例如，`motor` 与 `damper` 共同作用于单一关节，两个执行器经固定肌腱向两侧车轮施加同向或反向转矩，以及末端笛卡尔控制通过 `site` 传动映射到多个关节。

`actuatorfrc` 从 `mjData.actuator_force` 读取单个执行器的标量输出，因此其读数不包含关节级限幅。要观察传动合成与关节限幅后的执行器广义力，使用 `jointactuatorfrc`。若关节设置 `actuatorgravcomp="true"`，该关节的重力补偿也计入这个传感器的读数。 [官方力限幅说明与三个示例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#force-limits) · [关节力限幅](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-joint-actuatorfrcrange) · [肌腱力限幅](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#tendon-spatial-actuatorfrcrange) · [关节执行器力传感器](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#sensor-jointactuatorfrc)

#### 长度范围

`mjModel.actuator_lengthrange` 存储执行器传动可达长度的近似下界和上界，肌肉执行器利用它确定工作区间。在软约束模型中，“可达”的边界取决于所采用的近似。可以通过执行器的 `lengthrange` 显式指定、采用所连关节或肌腱的限位，或交给编译器自动估算。自动计算由 `compiler/lengthrange` 控制，在编译阶段并行处理不同执行器。结果保存至模型，写入 XML 或 MJB 后，下次加载可复用已有范围。

自动估算会分别沿传动方向施加负向或正向外力，用阻尼较强的仿真推进模型，待系统稳定后记录下界或上界。该过程启用关节和肌腱限位，并关闭接触、被动力、重力、摩擦损失与执行器自身的输出力。可行区间因此必须由限位或几何本身提供。比如，一根跨接世界与绕铰链转动的刚体的空间肌腱，长度随附着点的圆周运动变化，仍可获得有限范围。直接连接无限位铰链的执行器，或通过与该铰链角度成比例的固定肌腱相连时，则可能没有有限的长度范围。编译器报错时，无法仅凭该错误区分计算未收敛和范围无界。对于连接空间肌腱的肌肉模型，可先检查涉及的关节是否缺少限位，再根据需要调整自动计算参数。 [官方长度范围说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#length-range) · [编译器估算选项](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler-lengthrange)

#### 有状态执行器

有状态执行器带有内部动力学，内部变量称为激活状态，运行时存入 `mjData.act`。激活状态的含义取决于执行器类型。 [官方有状态执行器说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#stateful-actuators)

##### 激活状态限幅

`intvelocity` 将积分器与位置反馈执行器串联。控制输入是位置设定值的变化率，激活状态则是积分得到的位置设定值。纯速度执行器 `velocity` 直接对传动目标的速度作反馈。机器人中常见的是积分速度型实现，直接速度反馈在实体系统和仿真里都可能不稳定。

使用 `actrange` 可限制激活状态，避免位置设定值在关节到达限位后继续积分过远，导致反向输入一段时间后才重新获得控制效果。通过 `actlimited` 控制该限制是否启用。旋转传动的 `actrange` 使用原生单位弧度，独立于 `compiler/angle` 对关节 `range` 的角度单位设置。原文用两组 `-90 90` 度关节对比，第二组的 `intvelocity` 使用 `actrange="-1.57 1.57"` 约束设定值。 [官方双关节示例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cactrange) · [intvelocity 参数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#actuator-intvelocity)

##### 肌肉执行器

使用 `muscle` 可将肌肉力发生模型接到现有肌腱，例如在 `actuator` 段内写入 `<muscle name="mymuscle" tendon="mytendon"/>`。肌肉也可通过 `general` 配置。力生成与传动分别定义，具有生物力学意义的连接方式包括肌腱和关节传动。以下按肌腱传动说明。 [官方肌肉模型](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cmuscle) · [muscle 参数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#actuator-muscle)

**长度与归一化。** 生物力学中肌肉和肌腱串联。MuJoCo 中的肌腱路径负责提供几何长度和速度，其长度代表两者之和。模型假定生物肌腱不可伸长，长度 $L_T$ 恒定，生物肌肉长度 $L_M$ 随时间变化。$L_0$ 为最优肌长，表示肌肉在速度为零时产生最大主动拉力的长度。

$$
\texttt{actuator\_length}=L_T+L_M
$$

MuJoCo 依据传动长度区间及 `muscle/range` 给定的归一化工作区间（默认 $[0.75,1.05]$），由两个端点求出 $L_T$ 和 $L_0$。

$$
\frac{\texttt{actuator\_lengthrange}[i]-L_T}{L_0}=\texttt{range}[i],
\qquad i\in\{0,1\}
$$

运行时计算归一化长度 $L$ 和速度 $V$。

$$
L=\frac{\texttt{actuator\_length}-L_T}{L_0},
\qquad
V=\frac{\texttt{actuator\_velocity}}{L_0}.
$$

**力–长度–速度关系。** $F_L(L)$ 和 $F_V(V)$ 分别描述长度和速度对主动肌力的影响，二者乘积对应通用执行器的增益。$F_P(L)$ 是被动力项，对应偏置，独立于激活状态。归一化的力以及换算后的执行器输出为

$$
\begin{aligned}
\operatorname{FLV}(L,V,\texttt{act})&=F_L(L)F_V(V)\,\texttt{act}+F_P(L),\\
\texttt{actuator\_force}&=-F_0\operatorname{FLV}(L,V,\texttt{act}).
\end{aligned}
$$

负号表示正激活产生收缩拉力。$F_0$ 是零速度时的峰值主动肌力，与生理横截面积（PCSA）有关。可通过 `force` 给出已知值。使用默认值 `-1` 时，肌力计算按 $F_0=\texttt{scale}/\texttt{actuator\_acc0}$ 计算。`actuator_acc0` 是单位力通过该传动引起的关节加速度范数，因此几何和惯性也会影响估算结果。FLV 曲线的形状由 `lmin`、`lmax`、`vmax`、`fpmax`、`fvmax` 控制。肌肉实际覆盖曲线的哪个区段，通常比曲线细部的形状更影响模型表现。不同肌肉的工作区间可能覆盖上升段、下降段或两段，参数应结合具体测量的适用范围来解释。 [官方曲线与工作区间图](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cmuscle) · [官方 MATLAB FLV 函数](https://mujoco.readthedocs.io/en/3.3.6/_static/FLV.m)

**激活动力学。** 肌肉内部对控制输入按 $[0,1]$ 限幅。激活状态为一阶非线性滤波器的状态。令 $u$ 为限幅后的 `ctrl`，$a$ 为 `act`，$a_c$ 为按 $[0,1]$ 截取的 $a$。引擎使用 $a_c$ 计算时间常数，并使用 $a$ 计算控制输入与激活状态的差。

$$
\frac{da}{dt}=\frac{u-a}{\tau(u,a)},\qquad
\tau(u,a)=
\begin{cases}
\tau_{\mathrm{act}}(0.5+1.5a_c), & u-a>0,\\
\tau_{\mathrm{deact}}/(0.5+1.5a_c), & u-a\leq0.
\end{cases}
$$

`timeconst` 默认 $(\tau_{\mathrm{act}},\tau_{\mathrm{deact}})=(0.01,0.04)$ 秒。切换点对依赖梯度的优化可能有影响。`tausmooth` 为正时，通过 `mju_sigmoid` 在 $u-a=0$ 两侧各半个 `tausmooth` 的区间内平滑切换两支时间常数。 [官方激活方程](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cmuscle) · [3.3.6 引擎实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_util_misc.c) · [Millard 等，2013](https://doi.org/10.1115/1.4023390)

**参数与自定义。** 通用模型可直接使用默认值。希望整体调整肌力时，可在默认类中设定 `scale`。若有单块肌肉的峰值力或工作区间数据，则为该肌肉设置 `force` 或 `range`。用 `timeconst` 反映快慢肌纤维比例引起的响应差异时，可同时调整 `vmax`。需要替换增益、偏置或激活动力学时，可将 `general` 的 `gaintype`、`biastype` 或 `dyntype` 中相应的类型设为 `user`，并注册回调。标准传动几何计算仍提供 `actuator_length`、`actuator_velocity` 和 `actuator_lengthrange` 作为输入。 [官方参数与自定义入口](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cmuscle)

**与 OpenSim 的关系。** 两者的激活动力学和默认时间常数相同，FLV 形式略有差异，均拟合相近的实验数据。OpenSim 可建模肌腱弹性，MuJoCo 的内置模型假定肌腱不可伸长。可通过缩小肌肉工作区间，在归一化坐标中近似弹性肌腱对力–长度关系的影响。MuJoCo 将羽状角视为零，可通过减小肌力并调整工作区间近似羽状角的影响。

MuJoCo 的肌腱绕行几何支持球面和无限长圆柱面。路径中两个绕行几何体必须由一个固定 `site` 隔开，以便求路径时避免迭代。若将侧点 `sidesite` 放在几何体内部，可使用反向绕行，将肌腱路径约束为穿过几何体，这可用于近似 OpenSim 某些环面绕行的区域约束。查看器将贴面弧段画成直线，几何计算仍使用实际曲线解析求取长度与力臂。迁移 OpenSim 模型时需逐一核对绕行路径。 [官方 OpenSim 对照与四种绕行示意](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cmuscle) · [Zajac，1989](https://pubmed.ncbi.nlm.nih.gov/2676342/)

### 传感器

MJCF 的 `sensor` 支持多种传感器，自定义传感器可由 `mjcb_sensor` 回调求值。传感器用于读出模型状态或相关量，不直接改变模拟动力学，输出汇入 `mjData.sensordata`。 [官方传感器说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#sensors) · [MJCF sensor](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#sensor)

| 公共属性 | MuJoCo 3.3.6 中的语义 |
| --- | --- |
| `name` | 可选的传感器名称。 |
| `noise` | 保存噪声标准差，默认 `0`。MuJoCo 3.1.4 移除了引擎自动注入传感器噪声的功能，后续版本使用此值记录元数据。 |
| `cutoff` | 默认 `0`。设为正值时，实值型输出双侧限幅，非负型输出只限制上界。轴与四元数类型及 `geomfromto` 不应用此限幅。`simulate` 查看器也用此参数归一化传感器曲线。 [3.3.6 引擎实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_sensor.c) |
| `user` | 长度为 `nuser_sensor` 的用户数据，默认各项为 `0`。 |

### 相机

MuJoCo 提供用户可以自由操控的默认相机。也可通过 `camera` 将相机安装到运动学树上。 [官方相机建模说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#cameras)

- **外参**。相机坐标系默认固定在所属刚体上。通过 `mode` 和 `target` 可指定随刚体或其子树移动的跟踪模式，或让相机朝向指定目标。相机沿局部 $-Z$ 方向观察，局部 $+X$ 对应图像右方，$+Y$ 对应图像上方。
- **内参**。透视投影下，`fovy` 表示以度为单位的垂直视场角。正交投影下，该属性给出以长度为单位的竖直视野跨度。`ipd` 表示双目渲染和 VR 使用的瞳距。对于真实相机标定，可用 `focal` 表示水平方向和垂直方向各自的焦距，用 `principal` 表示主点偏移。使用标定内参时，按该组属性提供物理传感器尺寸 `sensorsize`、图像分辨率 `resolution` 和焦距，并可显示相机视锥。渲染输出的实际尺寸由渲染上下文决定。 [MJCF camera 属性](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-camera)

### 复合对象

复合对象（composite object）把现有 MuJoCo 元素组合起来。早期的复合类型用于粒子系统、绳索、布料和软体。3.3.6 仅支持 `cable`，它生成一条用球关节连接的不可伸长刚体链。重复对象可用 `<replicate>`，软体可用 `<flexcomp>`。

`<composite>` 相当于模型编译时展开的宏。编译器在它所在的 `<body>` 下生成子刚体，每个子刚体附带一个 geom。重新保存已编译的模型时，XML 中写出的是展开后的常规元素。生成器还可以创建蒙皮（skin），支持纹理和双三次插值细分。碰撞与动力学由子刚体及其 geom 决定，蒙皮只参与渲染。在查看器里关闭蒙皮、开启第 3 组 geom 和 tendon，可检查实际参与物理计算的结构。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#composite-objects) · [`composite` XML 参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-composite)

#### 线缆（`cable`）

线缆用一串胶囊体或盒体离散一维弹性物体，支持独立设置扭转刚度和弯曲刚度。刚度和惯性由模型参数及横截面形状决定，因此可以模拟皮带或电缆的各向异性。线缆是一棵运动学树，结构本身保持长度，无需额外约束，可以使用较大的时间步长。

线缆使用几何精确的弹性模型。模型沿横截面中心连成的中心线构建 Bishop 标架（无扭转标架），再将 geom 相对此标架的转动分解为扭转和弯曲。无应力构型可以设为直线或曲线，例如线圈弹簧。线缆依赖 MuJoCo 随附的 `mujoco.elasticity.cable` 插件。官方线圈案例用 `curve="cos(s) sin(s) s"` 定义螺旋线，并用 `twist` 和 `bend` 设置相应刚度。 [官方线圈案例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#composite-objects) · [官方皮带模型](https://github.com/google-deepmind/mujoco/blob/3.3.6/model/plugin/elasticity/belt.xml)

旧类型对应的建模方式如下。

| 旧复合类型 | 3.3.6 中的建模方式 |
| --- | --- |
| `particle` | 用 `<replicate>` 生成成组粒子 |
| `grid`、`cloth` | 用二维 flex 模拟薄的弹性结构 |
| `rope`、`loop` | 不可伸长、可弯扭的弹性杆用 `cable`，受拉且可以伸长的细绳用一维 flex |
| `box`、`cylinder`、`ellipsoid` | 用三维 flex 模拟体材料 |

[官方复合对象章节](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#composite-objects) · [官方粒子模型](https://github.com/google-deepmind/mujoco/blob/3.3.6/model/replicate/particle.xml)

### 可变形对象

MuJoCo 3.0 引入了可变形对象。`<deformable>` 下可定义用于显示的 `<skin>` 和参与动力学计算的 `<flex>`。flex 按需要产生接触力、约束力和被动力。`<flex>` 是运行时所需数据的底层表示，建模时通常用 `<flexcomp>` 自动生成。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#deformable-objects) · [`flex` XML 参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#deformable-flex) · [`flexcomp` XML 参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-flexcomp)

flex 的顶点由 MuJoCo 刚体承载，顶点之间用无质量、可伸长的单元连接。一维使用胶囊体，二维使用三角形，三维使用四面体。各维度都可设置用于圆滑几何外形的半径，一维和二维单元也因此具有体积。顶点刚体独立移动时，单元形状随之改变。

两个四面体接触时，最多涉及 8 个刚体。引擎照常在接触标架中计算接触力，再按权重把它分配给参与接触的刚体。接触点可以相对于所有参与刚体移动，接触 Jacobian 因此也按加权关系构造。将所有顶点分配给同一刚体，可以得到刚性 flex，用于刚性非凸网格的碰撞检测。普通 mesh geom 用凸化后的形状检测碰撞。 [官方原文与单元图](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#deformable-objects)

#### 形变模型

形变恢复可以由被动力或约束力实现。旧版用大量 tendon、tendon 约束和关节约束来近似可变形材料，规模较大时，模型编写和仿真计算的成本都会增加。flex 提供两种直接描述方式。

- **边长约束**。用软等式约束作用于一个 flex 的所有边，可以使用较大的时间步长。模型用集中参数表示刚度，剪切、体积变化等变形模式合并由同一套边参数近似。
- **离散连续体**。每个单元内的应力恒定，相当于分片线性有限元，可更精确地模拟弹性材料。用杨氏模量 `young` 和泊松比 `poisson` 描述材料，可区分剪切和体积变形的刚度。对应的超弹性模型是 Saint Venant–Kirchhoff。

[官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#deformable-objects) · [边参数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#flexcomp-edge) · [弹性参数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#flexcomp-elasticity)

#### 生成与可视化

`<flexcomp>` 可从网格生成顶点和刚体并连接单元，输入可以是四面体网格，也可以按规则直接生成网格及其他拓扑。大型模型会产生数千乃至数万个刚体、单元和边。即使是中等规模的 flex，自碰撞筛选也会影响仿真速度。官方三维软体案例使用 `dim="3"`、`type="grid"`、`count="24 4 4"`、`young="5e4"` 和 `poisson="0.2"`，并用 `selfcollide="none"` 关闭自碰撞。 [官方软体案例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#deformable-objects) · [自碰撞配置](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#flex-contact-selfcollide)

查看器可逐层隐藏外层四面体，便于检查内部网格划分。官方 Stanford Bunny 示例外层使用较小的四面体以提高碰撞表面的分辨率，内部使用较大的四面体以表示材料性质。可用 fTetWild 将表面网格转换成四面体网格。 [官方网格示例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#deformable-objects) · [fTetWild](https://github.com/wildmeshing/fTetWild)

### 包含其他文件

MJCF 用 `<include file="…"/>` 组合 XML 文件。解析器删除被包含文件的最外层元素，并把该元素的直接子元素插入主文件中 `<include>` 的位置。被包含文件需要是可解析的 XML，完整 MJCF 模型或带外层包装的元素片段都可以作为输入。

多个场景可以复用机器人模型，多份模型也可共享材质等资产。官方以 Modular Prosthetic Limb（MPL）系列模型说明这种组织方式。解析器允许包含后的文件出现多个 `<worldbody>`，并把它们合并为一棵树。类似 `<compiler angle="…">` 的全局设置若重复定义，则以展开所有 `<include>` 后最后一次定义为准。例如，弧度场景在自身 `<compiler>` 后包含按度数建模的机器人，若机器人文件的 `<compiler>` 最后把 `angle` 设成 `degree`，整个合成模型的角度都会按度数解释。3.3.6 的 MJCF 使用局部坐标，旧版 `coordinate="global"` 已移除。

合并后同类型元素仍需名称唯一。一个 XML 文件在同一次解析中只能被包含一次。这个限制同时避免名称重复和循环包含。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#including-files) · [`include` XML 参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#include) · [坐标设置](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler-coordinate)

### 元素命名

大多数 MJCF 元素可通过 `name` 命名。名称区分大小写，在同一元素类型内必须唯一。编译器用名称解析引用，并将名称写入 `mjModel`，供运行时查询。可选名称可在这些场合使用。

- 跨元素引用。空间 tendon 用 site 的名称指定途经点。资产也要有名称，可由对应文件名隐式生成。
- 查看可视标签。查看器可按元素类型显示名称，无名称时显示 `body 7` 一类的标签。
- 运行时定位元素。`mj_name2id` 按类型和名称查索引，`mj_id2name` 按类型和索引查名称。编辑模型可能改变索引。
- 解释模型结构。名称适合标记需要定位的元素，较长的说明可写在 XML 注释里。

[官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#naming-elements) · [C API](https://mujoco.readthedocs.io/en/3.3.6/APIreference/APIfunctions.html#mj-name2id)


### URDF 扩展

URDF（Unified Robot Description Format）可描述 MuJoCo 模型元素的一部分。在标准 URDF 的根元素 `<robot>` 下，可以添加 MuJoCo 专用的 `<mujoco>`，并在其中设置 `<compiler>`、`<option>`、`<size>`。这些元素沿用 MJCF 的功能。`compiler` 可设置 `meshdir`、`balanceinertia` 等属性，帮助导入网格和处理某些已有模型中的非物理惯性参数。

| `compiler` 属性 | MJCF 默认值 | URDF 导入 |
| --- | --- | --- |
| `strippath` | `false` | 默认 `true` |
| `angle` | `degree` | 解析器始终使用 `radian` |
| `fusestatic` | `false` | 默认 `true` |
| `discardvisual` | `false` | 默认 `true` |

解析器会对 MJCF 做模式校验。URDF 文件及其 MuJoCo 扩展跳过这项校验，属性名拼错时可能被静默忽略。若需要兼容持续变化的 URDF，又要用到更多 MuJoCo 功能，可以先加载 URDF 并保存为 MJCF，再用 `<include>` 组织附加内容，便于重新转换。只需迁移一次时，可直接维护转换后的 MJCF。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#urdf-extensions) · [编译选项](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler)

### 动作捕捉刚体（MoCap body）

动作捕捉刚体是世界刚体的直接子刚体，没有关节，并设有 `mocap="true"`。程序可从动作捕捉系统（如 Vicon）或 VR 控制器读入位姿，在每个仿真步写入 `mjData.mocap_pos` 和 `mjData.mocap_quat`。`simulate` 可用鼠标移动动作捕捉刚体。3.3.6 建模页此处把结构名写成了 `mjModel`，仿真文档给出的运行时字段属于 `mjData`。 [官方原文和演示](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#mocap-bodies) · [仿真状态与输入](https://mujoco.readthedocs.io/en/3.3.6/programming/simulation.html#state-and-control)

仿真器按固定刚体处理动作捕捉刚体。即使程序逐步更新其位姿，引擎也不会据此推算其速度。它与动态刚体接触时，接触的相对速度中缺少动作捕捉刚体的速度贡献。在探头推开粒子的案例里，直接驱动探头会使接触力偏小、粒子较慢被推开。外部输入的位姿也可能与接触约束冲突，使复杂模型失稳。

可以增加一个常规动态刚体，用 `<equality>` 下的 `<weld>` 将它约束到动作捕捉刚体，实际接触由动态刚体参与。隐式处理的约束可在保持仿真稳定的情况下产生较大的跟踪力。若手部接触桌面，动作捕捉目标仍可能穿过桌面，跟踪与接触便会竞争。通过调节焊接约束和接触各自的 `solref`、`solimp`，可控制物体在冲突时跟随多少。 [官方手部案例](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#mocap-bodies) · [焊接约束](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#equality-weld)

### 内存分配

`mj_makeData` 创建 `mjData` 时预分配仿真所需的工作内存。仿真运行时无需向堆分配器申请这部分内存。预分配包含两块连续内存。

| 内存块 | 内容 |
| --- | --- |
| `mjData.buffer` | 定长数组 |
| `mjData.arena` | 变长数组，接触和约束相关数组从起始端分配，栈数组从末端分配 |

`<size memory="…">` 指定 `arena` 的总容量。`mj_resetData` 等操作之后，`arena` 中变长数组的指针可以是 `NULL`。内存耗尽时，结果取决于申请的用途。

| 分配失败位置 | 本时间步的行为 |
| --- | --- |
| 接触 | 发出警告，停止添加后续接触，仿真继续 |
| 约束 | 发出警告，禁用约束求解器，仿真继续。此时动力学行为会变化，例如初始化阶段有许多刚体临时重叠时，可以让仿真继续 |
| 栈 | 触发硬错误 |

接触数量和栈用量会随运行状态变化，无法预先算出恰好的 `arena` 容量。默认启发式按最坏条件下 100 个接触和 500 个标量约束预留空间。如果容量不足，可先增大 `memory`，让模型经历预计最拥挤的接触构型，再读 `mjData.maxuse_arena`。该字段记录上次重置以来的峰值，`simulate` 左下角以总容量的比例显示。需要的空间通常是 CG 最少、Newton 其次、PGS 最多。官方在探索模型时，通常把所遇最坏工况下的占用率调到约 50%。

内存分配机制自 2.3.0 起发生变化。旧版 `njmax` 限制约束数，`nconmax` 限制接触数，`nstack` 限制栈大小。3.3.6 以 `memory` 配置 `arena`，旧属性仍有各自的兼容语义。建模原文的旧版属性顺序有误，此处按 XML 参考的定义标注。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#memory-allocation) · [`size` XML 参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#size) · [旧版分配方式](https://mujoco.readthedocs.io/en/2.2.2/modeling.html#model-sizes)

## 建模技巧

### 性能调优

用 `simulate` 的内置 profiler 观察交互式调参结果，也可用 `testspeed` 获得更细的性能数据。先看耗时最多的环节，再挑参数。MJX 有独立的性能建议。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#performance-tuning) · [仿真工具](https://mujoco.readthedocs.io/en/3.3.6/programming/samples.html) · [MJX 指南](https://mujoco.readthedocs.io/en/3.3.6/mjx.html)

1. **时间步长 `timestep`**。默认值优先保证稳定性。逐步增大，寻找在目标工况下保持稳定的最大步长。再增大会出现发散，阈值因模型而异。
2. **积分器 `integrator`**。官方通常推荐先选 `implicitfast`，具体取舍见数值积分章节。 [数值积分](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#numerical-integration)
3. **约束 Jacobian `jacobian`**。比较 `dense` 和 `sparse` 的实际性能。两者分别走稠密和稀疏代数路径，计算目标相同。`auto` 的启发式选择有时会错过更快的一项。
4. **约束求解器 `solver`**。默认的 Newton 通常最快，因为所需迭代次数少。大型模型可试 CG，自由度比约束数多的模型可试 PGS。也可调低 `iterations` 或调高停止阈值 `tolerance`。Newton 一般 2–3 次迭代收敛，最后一次带来的精度提升可能对结果无可见影响。
5. **碰撞检测**。用 `contype` 和 `conaffinity` 剪掉不需要检查的几何体对。可用基本体代替网格进行碰撞。碰撞分派表中的专用配对通常比通用凸碰撞器 `mjc_Convex` 更便宜，SDF 几何体参与的碰撞最耗时。必须保留网格时，可用 trimesh、Blender、MeshLab 等工具简化网格，或用 CoACD 做凸分解。 [碰撞检测](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#collision-detection) · [3.3.6 碰撞分派表](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_collision_driver.c)
6. **摩擦锥 `cone`**。椭圆锥更精确，与较高的 `impratio` 配合时更能抑制滑移。若更重视速度，可试棱锥近似。
7. **浮点精度**。默认使用 64 位浮点。大型模型多线程运行且内存访问是瓶颈时，重新编译为 32 位浮点有可能获得最高约两倍的吞吐量。 [`mjtNum`](https://mujoco.readthedocs.io/en/3.3.6/APIreference/APItypes.html#mjtnum)

### 防止滑移

在 `simulate` 中显示接触点和接触力，先判断滑移发生在哪里、受力沿什么方向。可通过 `meansize`、`contactwidth`、`contactheight`、`forcewidth` 或 `visual/map` 下的 `force` 改善显示比例。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#preventing-slip)

**所需接触力超出摩擦锥**。法向力不足时，检查夹爪能提供的法向力与滑动摩擦系数的乘积是否显著大于物体重量。也可调整 `friction` 中的滑动摩擦系数。需要抗旋转力矩时，可将 `condim` 设为 4 或 6 并给出相应的摩擦系数。`condim="4"` 加入绕法向轴的扭转摩擦，`condim="6"` 还加入绕两个切向轴的滚动摩擦。 [接触维数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-geom-condim)

**接触几何限制了力或力矩**。通过调整夹爪或被夹物的接触面增加接触点，例如增加凸起，使法向力也能抵抗滑移。平坦表面使用通用凸碰撞器时，可试 `multiccd`，让碰撞检测生成多个接触点。可确认 `nativeccd` 已启用，3.3.6 默认就采用这个原生凸碰撞管线。 [`multiccd`](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-flag-multiccd) · [`nativeccd`](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-flag-nativeccd)

**高频、小幅振动**。控制器增益过高，或接触、关节的黏滑反馈激发机构固有振动，都可能导致这个问题。可先观察接触力，并试着减小 `timestep`、增大相关关节的 `armature`。若振动来自显式阻尼的反馈，可改用 `implicit` 或 `implicitfast` 积分器。 [数值积分](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#numerical-integration)

**缓慢滑移**。MuJoCo 的软接触模型允许缓慢滑移，以使逆动力学有定义。用椭圆摩擦锥并提高 `impratio` 可以减轻缓慢滑移。将 `noslip_iterations` 设为正整数可启用 NoSlip 后处理求解器，通常 1–3 次迭代即可。该求解器能消除这种滑移，会增加计算开销，也使对应的逆动力学不再具有良好定义。 [`impratio`](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-impratio) · [`noslip_iterations`](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-noslip-iterations)

### 回差

齿轮间隙会使电机先转过一小段，负载侧才开始转动。外力作用在负载侧时，负载也可先转过这段间隙。在同一个刚体上定义位置和轴向都相同的两个 hinge joint，可以模拟回差。刚体相对父体的转角为 $q_1+q_2$。执行器只驱动 `J1`，`J2` 由狭窄的关节限位约束在零附近。

```xml
<mujoco model="backlash">
  <compiler angle="degree"/>
  <worldbody>
    <body>
      <!-- 电机侧的反射惯量避免关节空间惯性矩阵奇异。 -->
      <joint name="J1" type="hinge" pos="0 0 0" axis="0 0 1" armature="0.01"/>
      <joint name="J2" type="hinge" pos="0 0 0" axis="0 0 1" limited="true" range="-1 1"/>
      <geom type="box" size="0.07 0.02 0.02" pos="0.07 0 0"/>
    </body>
  </worldbody>
  <actuator>
    <motor joint="J1"/>
  </actuator>
</mujoco>
```

`J1` 的 `armature` 很重要。若它为零，两个关节可向相反方向加速而不产生刚体的转动，关节空间惯性矩阵可能奇异。可以用 `solreflimit`、`solimplimit` 调整限位的软硬。还可用软等式约束 $q_2=0$ 模拟回差，设置阻抗在零位附近较低，随偏差增大而升高。软等式约束可让间隙到限位的过渡更平滑，并一直提供约束违反量或约束力。 [官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#backlash) · [关节限位参数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-joint-solreflimit)

### 恢复系数

`solref` 的两个值均非正时，采用直接参数格式 $(-k,-b)$，$k$ 和 $b$ 分别是刚度和阻尼参数，并按约束阻抗进行缩放。要近似完全弹性恢复，可取足够大的刚度并把阻尼设为零。下面的球与平面发生接触时，`solref="-1000 0"` 产生近似于 1 的恢复系数。一次软接触会持续多个时间步，步内的隐式形变可能改变能量。在这个例子中，能量围绕初始值波动，球的回弹高度长时间保持近似不变。

```xml
<mujoco model="restitution">
  <worldbody>
    <geom type="plane" size="1 1 0.1"/>
    <body pos="0 0 1">
      <freejoint/>
      <!-- 直接格式的阻尼设为零。 -->
      <geom type="sphere" size="0.1" solref="-1000 0"/>
    </body>
  </worldbody>
</mujoco>
```

[官方原文](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#restitution) · [求解器参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#solver-parameters)
