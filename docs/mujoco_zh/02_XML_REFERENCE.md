# MuJoCo 3.3.6 MJCF XML 属性字典

本页是 MuJoCo 3.3.6 官方 XML Reference 的中文属性参考。[建模指南](01_MODELING.md)解释跨元素的建模规则。本页按完整元素路径定位属性，同名标签位于不同路径时应分别查阅。示例使用 3.3.6，API、标签、枚举和属性名保留英文。 [官方 XML Reference](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html) · [3.3.6 文档源码](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst) · [Apache 2.0](LICENSE)

中文释义覆盖附录 169 条路径下实际接受的 1,446 个路径–属性组合。附录还标注了文档列出但 3.3.6 读取器拒绝的两项。复用字段从相应模板、通用字段或同名实例属性查阅。另有一节说明 schema 表外的元元素。

## 查阅约定

- 属性表中，`real(n)` 表示 $n$ 个以空白分隔的实数，`int(n)` 表示 $n$ 个整数。参数列中的枚举是合法 XML 写法。
- 「默认值」与「可选」分别描述源文给出的默认和是否必须指定。某些值由编译器计算，或由活动 `<default>` 类覆盖，按对应属性的条件解释。
- 同一元素的框架朝向只指定一种。空间坐标、默认继承和编译规则见 [MJCF 建模](01_MODELING.md)。
- 本版官方文档允许通过 `<include>` 和 `<frame>` 等元元素组织源模型。元元素在解析或编译时生效，具体合法位置应看同版官方规则。 [MJCF 结构说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#xml-schema)

## `<mujoco>`：模型根元素

每份 MJCF 模型文件有且只有一个 `<mujoco>` 根元素。

| 属性 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `model` | `string` | `MuJoCo Model` | 模型名称，官方交互仿真器 `simulate.cc` 在标题栏显示该名称。 |

[MuJoCo 3.3.6 XML Reference · mujoco](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#mujoco)

## `<option>`：仿真选项

`<option>` 的内容对应 `mjModel.opt` 中的 `mjOption`。这些参数在编译时复制到低层模型，供仿真使用，也可在运行时调整。

| 属性 | 类型或可选值 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `timestep` | `real` | `0.002` | 仿真步长，单位为秒。较小的步长通常提高精度与稳定性。调试时可同时观察内部计时器记录的步耗时和约束行为。官方给出的实时估算条件是步长大于一次动力学求值的 CPU 耗时，`RK4` 每步求值四次。 |
| `apirate` | `real` | `100` | 官方参考所述 socket API 的更新调用频率，单位为 Hz。用于模拟通信带宽受限的设备，物理步长由 `timestep` 决定。 |
| `impratio` | `real` | `1` | 椭圆摩擦锥中，摩擦方向相对于法向的约束阻抗比。大于 1 可减少滑动，摩擦系数保持原值。金字塔摩擦锥的各基向量混合法向与摩擦分量，原文建议避免在该模式使用过高的比值。 |
| `gravity` | `real(3)` | `0 0 -9.81` | 世界坐标系下的重力加速度。默认世界坐标的 +Z 朝上，查看器的相机与扰动操作沿用这一约定。 |
| `wind` | `real(3)` | `0 0 0` | 流体介质的速度向量。刚体的三维平动速度减去该向量后，所得相对速度用于计算黏滞力、升力和阻力。 |
| `magnetic` | `real(3)` | `0 -0.5 0` | 全局磁通向量。磁力计在其安装 `site` 的坐标系中返回该向量。 |
| `density` | `real` | `0` | 流体介质密度，用于计算与相对速度平方相关的升力和阻力。设为 `0` 时禁用这两类力。SI 下空气约为 1.2 kg/m³，水约为 1000 kg/m³，具体值随温度变化。刚体质量和惯量的推断使用 `geom/density`。 |
| `viscosity` | `real` | `0` | 流体介质的动力黏度，用于计算与相对速度线性相关的黏滞力。设为 `0` 时禁用该力。SI 下空气约为 0.00002 Pa·s，水约为 0.0009 Pa·s，具体值随温度变化。`Euler` 对关节阻尼作隐式积分，对刚体黏滞力按显式项处理。 |
| `o_margin` | `real` | `0` | `flag/override` 启用时，覆盖接触对的 `margin`。其余情况下使用 `geom` 或显式 `pair` 对应的配置。`gap` 仍由相应元素配置。 |
| `o_solref` | `real(2)` | `0.02 1` | `flag/override` 启用时，覆盖活动接触对的 `solref`。参数采用标准格式的时间常数与阻尼比，或直接格式的负刚度与负阻尼。 |
| `o_solimp` | `real(5)` | `0.9 0.95 0.001 0.5 2` | `flag/override` 启用时，覆盖活动接触对的约束阻抗参数 `solimp`。 |
| `o_friction` | `real(5)` | `1 1 0.005 0.0001 0.0001` | `flag/override` 启用时，覆盖活动接触对的摩擦系数。五个分量依次表示两个切向滑动、一个扭转和两个滚动摩擦系数。 |
| `integrator` | `[Euler, RK4, implicit, implicitfast]` | `Euler` | 数值积分器。`Euler` 为半隐式 Euler，`RK4` 为固定步长四阶 Runge–Kutta，`implicit` 对速度采用隐式 Euler，`implicitfast` 省略科里奥利力和离心力项对速度的导数。 |
| `cone` | `[pyramidal, elliptic]` | `pyramidal` | 接触摩擦锥类型。`elliptic` 使用椭圆锥，`pyramidal` 使用金字塔近似，后者在一些模型上求解更快、更稳定。 |
| `jacobian` | `[dense, sparse, auto]` | `auto` | 约束雅可比矩阵及其派生矩阵的存储方式。`auto` 在自由度数不超过 60 时选用 `dense`，超过 60 时选用 `sparse`。 |
| `solver` | `[PGS, CG, Newton]` | `Newton` | 约束求解器算法，分别对应投影 Gauss–Seidel、共轭梯度、Newton 法。 |
| `iterations` | `int` | `100` | 主约束求解器的迭代上限，可通过 `mjData.solver` 或查看器分析器观察收敛情况。 |
| `tolerance` | `real` | `1e-8` | 主约束求解器的提早终止阈值。`PGS` 针对相邻迭代的代价改善量判断，`CG` 和 `Newton` 取代价改善量和梯度范数中的较小值。设为 `0` 时关闭此机制。 |
| `ls_iterations` | `int` | `50` | `CG` 和 `Newton` 每轮线搜索的迭代上限，一次求解最多执行 `iterations × ls_iterations` 次线搜索迭代。 |
| `ls_tolerance` | `real` | `0.01` | 线搜索的提早终止阈值。 |
| `noslip_iterations` | `int` | `0` | Noslip 后处理的迭代上限。它在主求解器之后以改进的 `PGS` 抑制软约束在摩擦方向上的滑移或漂移。设为 `0` 时跳过此步骤。 |
| `noslip_tolerance` | `real` | `1e-6` | Noslip 求解器的提早终止阈值。 |
| `ccd_iterations` | `int` | `50` | 凸体碰撞算法的迭代上限。几何体长宽比极大时可能需要调整。 |
| `ccd_tolerance` | `real` | `1e-6` | 凸体碰撞算法的提早终止阈值。 |
| `sdf_iterations` | `int` | `10` | 有符号距离场（SDF）碰撞中，每个初始点的迭代次数。 |
| `sdf_initpoints` | `int` | `40` | SDF 碰撞查找接触时使用的初始点数。 |
| `actuatorgroupdisable` | `int(31)`，可省略 | 未填写时启用全部组 | 最多列出 31 个待禁用的组编号，每项须在 `0–30`。属于这些 `group` 的执行器输出力为零，有内部激活状态的执行器也停止积分该状态。 |

[MuJoCo 3.3.6 XML Reference · option](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option) · [接触参数覆盖](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#contact-override) · [覆盖参数的源码默认值](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_io.c#L107-L114)

### `<option>/<flag>`

所有属性均使用枚举 `[disable, enable]`。运行时，标准功能由 `mjModel.opt.disableflags` 记录关闭位，可选功能由 `mjModel.opt.enableflags` 记录启用位。两个整数均为 0 时恢复默认开关状态。同一个 `<option>` 中至多放一个 `<flag>`。

| 属性 | 默认值 | 设置效果 |
| --- | --- | --- |
| `constraint` | `enable` | `disable` 跳过标准约束求解流程，仿真不施加约束力。要计算下列某类约束，须同时启用总开关及对应类别。 |
| `equality` | `enable` | `disable` 停止计算等式约束。 |
| `frictionloss` | `enable` | `disable` 停止计算关节或肌腱的干摩擦损失约束。接触摩擦由接触约束处理。 |
| `limit` | `enable` | `disable` 停止计算关节与肌腱的限位约束。 |
| `contact` | `enable` | `disable` 关闭碰撞检测及接触约束计算。 |
| `spring` | `enable` | `disable` 关闭被动关节弹簧和肌腱弹簧。 |
| `damper` | `enable` | `disable` 关闭被动关节阻尼和肌腱阻尼。3.3.6 原文把该 XML 属性写作 `damping`，同版本解析器接受的拼写是 `damper`。 |
| `gravity` | `enable` | `disable` 在仿真计算中采用零重力，保留 `mjOption.gravity` 原值以便重新启用。 |
| `clampctrl` | `enable` | `disable` 取消全部执行器的控制输入限幅，即使单个执行器配置了控制限幅。 |
| `warmstart` | `enable` | `disable` 取消约束求解器的热启动。默认以上一时间步的解初始化迭代。独立状态的动力学求值可关闭此项。 |
| `filterparent` | `enable` | `disable` 取消针对父子刚体之间几何体配对的该项碰撞过滤。其他碰撞筛选规则仍独立生效。 |
| `actuation` | `enable` | `disable` 停止标准执行器力及内部状态动力学的计算，仿真不施加执行器力。 |
| `refsafe` | `enable` | 启用时，对正值标准格式的每项活动约束使用 `max(solref[0], 2*timestep)` 作为实际时间常数。关闭此项即取消该下限。直接格式的非正值参数不走此分支。 |
| `sensor` | `enable` | `disable` 停止更新传感器数据。仿真启动时即关闭则值为零，运行途中关闭则保留最近一次计算值。 |
| `midphase` | `enable` | `disable` 跳过使用静态轴对齐包围盒层次结构（AABB BVH）的中间阶段过滤，逐对检测所有允许发生碰撞的几何体对。 |
| `nativeccd` | `enable` | 启用时使用 MuJoCo 原生凸体碰撞管线，关闭时使用 `libccd`。 |
| `island` | `enable` | 启用时划分约束岛。不同岛之间没有交互，其约束与自由度可以独立求解。3.3.6 的 `PGS` 尚不支持利用约束岛求解。 |
| `eulerdamp` | `enable` | `disable` 关闭 `Euler` 积分器针对关节阻尼的隐式处理。 |
| `autoreset` | `enable` | `disable` 关闭检测到数值异常时对仿真状态的自动重置。 |
| `override` | `disable` | `enable` 使用 `<option>` 中的 `o_margin`、`o_solref`、`o_solimp`、`o_friction` 覆盖接触参数。 |
| `energy` | `disable` | `enable` 计算势能和动能，分别写入 `mjData.energy[0]` 和 `mjData.energy[1]`。势能包括重力势能和关节、肌腱、`flex` 的被动弹簧势能，动能为 $\tfrac12 v^\mathsf{T}Mv$。约束本身的势能和动能不计入，能量传感器也可触发计算。 |
| `fwdinv` | `disable` | `enable` 在正向动力学之后自动运行逆动力学，3.3.6 中 `mjData.solver_fwdinv[0]` 记录正向与逆向广义约束力之差的范数，`[1]` 记录正向施加的广义力与逆动力学求得的广义力之差的范数。两项都在广义坐标下计算，且未归一化。 |
| `invdiscrete` | `disable` | `enable` 后，`mj_inverse` 将 `qacc` 解释为相邻速度的有限差分 $(v_{t+h}-v_t)/h$，还原单步积分器对质量矩阵的修正 $M\to M-hD$。适用于 `Euler`、`implicit`、`implicitfast`。 |
| `multiccd` | `disable` | `enable` 后，使用通用凸体碰撞器的几何体对（如网格对网格）可以生成多个接触点，有助于描述两块平面接触并减轻滑移或摇摆。实现取决于所选的凸体碰撞管线。 |

同时关闭 `spring` 和 `damper` 会关闭全部被动力，包括重力补偿、流体力、`mjcb_passive` 回调提供的力，以及声明 `mjPLUGIN_PASSIVE` 的插件计算的力。

[MuJoCo 3.3.6 XML Reference · option/flag](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-flag) · [开关的实际解析逻辑](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L1186-L1215) · [正值 `solref` 的步长保护](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_core_constraint.c#L1261-L1281) · [正逆动力学比较的源码](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_inverse.c#L262-L298)

## `<compiler>`：解析和编译选项

这些全局设置在加载模型时生效。解析和编译结束后，仿真使用编译结果。

| 属性 | 类型或可选值 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `autolimits` | `[false, true]` | `true` | 允许根据对应范围属性推断是否启用限位或限幅，如关节和肌腱的 `limited`、执行器的 `forcelimited`、`ctrllimited` 和 `actlimited`。关闭自动推断后，配置范围时须显式声明对应开关。例如，限制关节须同时写 `limited="true"` 和 `range="min max"`。 |
| `boundmass` | `real` | `0` | 除世界体外，每个刚体质量的下限。正值可给导入模型中的无质量活动刚体补足质量。 |
| `boundinertia` | `real` | `0` | 除世界体外，每个刚体在主惯性坐标系下各对角惯量分量的下限。 |
| `settotalmass` | `real` | `-1` | 正值使编译器在其他质量和惯量处理完成后，按同一比例缩放各刚体的质量与惯量，使总质量达到该值。世界体质量为零，编译后的模型可用 `mj_setTotalmass` 执行同类缩放。 |
| `balanceinertia` | `[false, true]` | `false` | 三个主惯量 $A,B,C$ 须满足任意两个之和不小于第三个。遇到不满足条件的量，`true` 会直接把三个主惯量都替换成其平均值，默认则报编译错误。 |
| `strippath` | `[false, true]` | MJCF 为 `false`，URDF 为 `true` | 设为 `true` 时，从模型引用的文件名中去掉目录部分，便于在不同目录结构间迁移模型。 |
| `coordinate` | `[local, global]`（历史枚举） | `local` | 3.3.6 使用局部坐标，`global` 已移除，指定后报错。含 `coordinate="global"` 的旧模型可用 MuJoCo 2.3.3 或更早版本加载并保存后转换。 |
| `angle` | `[radian, degree]` | MJCF 为 `degree`，URDF 固定 `radian` | 指定 MJCF 源文件使用的角度单位。编译器将度转换为弧度，`mjModel` 总是使用弧度。加载 URDF 时，解析器固定使用弧度。 |
| `fitaabb` | `[false, true]` | `false` | 当 `geom` 指定用几何基元拟合网格时，`true` 使用网格的轴对齐包围盒，`false` 使用网格的等效惯性盒。基元类型由对应的 `geom` 指定。 |
| `eulerseq` | `string` | `xyz` | 所有有空间坐标系元素的 `euler` 旋转顺序。必须恰好含三个取自 `x y z X Y Z` 的字符。小写表示随坐标系转动的内禀轴，大写表示在父坐标系中固定的外禀轴。URDF 的 `rpy` 对应 MJCF 的 `XYZ`。 |
| `meshdir` | `string` | 可省略 | 网格、高度场文件的查找目录。先按 `strippath` 处理文件名。若文件名是绝对路径则直接使用。若此属性是绝对路径，将文件名接到该目录。否则将此目录（如有）和文件名接到主 MJCF 文件所在目录。 |
| `texturedir` | `string` | 可省略 | 纹理文件的查找目录，路径解析规则与 `meshdir` 相同。 |
| `assetdir` | `string` | 可省略 | 同时设置 `meshdir` 和 `texturedir` 的目录，各属性单独明确设置的值优先。 |
| `discardvisual` | `[false, true]` | MJCF 为 `false`，URDF 为 `true` | 设为 `true` 时，移除全部材质和纹理、无元素引用且 `contype=conaffinity=0` 的几何体，以及没有几何体引用的网格。如果某个移除的几何体曾参与惯量推断，编译器改用显式 `<inertial>` 保存其作用。模型动力学保持一致，但 `mj_ray` 和基于它的测距传感器的结果可能变化。 |
| `usethread` | `[false, true]` | `true` | 允许编译器多线程运行，3.3.6 用于并行加载网格和计算执行器长度范围。 |
| `fusestatic` | `[false, true]` | MJCF 为 `false`，URDF 为 `true` | 设为 `true` 时，把可合并的静态刚体并入父刚体，并重挂其元素。被其他元素引用的刚体，以及包含被 `force` 或 `torque` 传感器引用的 `site` 的刚体，会保留。此优化保持运动学和动力学，常用于含许多占位刚体的 URDF。 |
| `inertiafromgeom` | `[false, true, auto]` | `auto` | `false` 要求需要质量和惯量的刚体显式填写 `<inertial>`。`true` 从附属几何体推断质量和惯量，并覆盖显式惯性值。`auto` 在缺失 `<inertial>` 时推断。 |
| `alignfree` | `[false, true]` | `false` | 控制自由关节对齐优化的默认行为。启用时，有自由关节且没有子刚体的刚体可自动将刚体框架、自由关节与惯性框架对齐，以加快仿真并改善数值稳定性。`freejoint/align` 可针对单个自由关节设置。 |
| `inertiagrouprange` | `int(2)` | `0 5` | 启用几何体惯量推断时，仅使用 `group` 编号落在此闭区间的几何体。世界体上的几何体自动跳过。 |
| `saveinertial` | `[false, true]` | `false` | 设为 `true` 时，保存 XML 会为所有刚体写出显式的 `<inertial>`。 |

[MuJoCo 3.3.6 XML Reference · compiler](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler) · [自由关节对齐](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-freejoint-align)

### `<compiler>/<lengthrange>`

这些设置控制编译器如何为执行器求取传动长度的可行区间。同一个 `<compiler>` 中至多放一个 `<lengthrange>`。省略整个元素时，表中的默认值仍生效。要完全关闭自动计算，可写 `<lengthrange mode="none"/>`。

| 属性 | 类型或可选值 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `mode` | `[none, muscle, muscleuser, all]` | `muscle` | `none` 禁用长度范围计算。`muscle` 处理 `gaintype` 或 `biastype` 为 `muscle` 的执行器。`muscleuser` 还处理其中任一类型为 `user` 的执行器。`all` 处理所有执行器。肌肉模型需要有效的长度范围。 |
| `useexisting` | `[false, true]` | `true` | 如果执行器已有有效的长度范围（第一项小于第二项），默认直接沿用，跳过内部仿真。模型几何改变后可设为 `false` 以重算。 |
| `uselimit` | `[false, true]` | `false` | 设为 `true` 后，连接到一个已设限的关节或肌腱的执行器可直接复制该限位，跳过内部仿真。复杂模型中，肌腱的实际可行范围可能比其单独的限位窄。 |
| `accel` | `real` | `20` | 内部仿真施加推向最短和最长位置的力，令所产生的关节空间加速度向量范数等于此值。 |
| `maxforce` | `real` | `0` | 执行器力矩臂很小时，按 `accel` 算出的力可能很大。正值限制内部仿真施力的范数，`0` 关闭该限制。 |
| `timeconst` | `real` | `1` | 每步将关节速度缩小以引入人工阻尼，无新加速度时速度指数衰减。此值为衰减时间常数，单位为秒。 |
| `timestep` | `real` | `0.01` | 内部仿真的步长，单位为秒。`0` 表示采用模型的仿真步长。 |
| `inttotal` | `real` | `10` | 每个执行器在每个方向上的内部仿真总时长，单位为秒。每次仿真从 `qpos0` 初始化，并预期在此时间内趋稳。 |
| `interval` | `real` | `2` | 收集并分析长度的末段时间窗，单位为秒。记录该方向上的极值，并用窗内最大长度与最小长度之差衡量收敛。差值偏大可能是仿真尚未趋稳，也可能是约束不足导致范围无界。内部仿真关闭接触，范围由关节和肌腱限位及整体几何决定。 |
| `tolrange` | `real` | `0.05` | 用末段时间窗内的长度变化范围除以仿真得到的总长度范围，超过该阈值时视为未收敛并报编译错误。调高阈值可放宽判定，也可能接受不准确的区间。 |

[MuJoCo 3.3.6 XML Reference · compiler/lengthrange](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler-lengthrange) · [执行器长度范围](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#length-range)

## `<size>`：内存及模型容量

这些属性控制无法单凭模型元素数量确定的容量。它们属于编译后的结构参数，改动后应重新编译模型。

| 属性 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `memory` | `string` | `-1` | `mjData.arena` 中供动态数组使用的内存容量，单位为字节。`-1` 让编译器估算。可在非负整数后加 `K M G T P E` 的任一字母，3.3.6 同时接受小写，按 $2^{10}$ 的整数次幂换算，例如 `16M` 为 16 MiB。 |
| `njmax` | `int` | `-1` | 旧属性。2.3.0 之前表示允许的约束数量上限，3.3.6 用该值估算旧方案对应的 arena 容量。与 `memory` 同时指定非默认值会报错。 |
| `nconmax` | `int` | `-1` | 旧属性。正值限制运行时接触数量，尝试添加超出上限的接触时会丢弃并告警。`0` 跳过碰撞检测，`-1` 取消该显式上限。使用自动估算 arena 时，3.3.6 仍会用此值参与容量估算。 |
| `nstack` | `int` | `-1` | 旧属性。2.3.0 之前表示栈的最大容量。3.3.6 中设置后，先计入 `nstack * sizeof(mjtNum)` 字节，再加上约束求解相关空间并向上取整至整 MiB。与 `memory` 同时指定非默认值会报错。 |
| `nuserdata` | `int` | `0` | `mjData.userdata` 的元素数，用于保存自定义动态变量。 |
| `nkey` | `int` | `0` | 编译后的模型分配的关键帧数量，取此值和 `<keyframe>` 内的 `<key>` 数量中的较大值。交互式模拟器可以将系统状态快照保存为关键帧。 |
| `nuser_body` | `int` | `-1` | 每个 `body` 的自定义 `user` 参数数量。 |
| `nuser_jnt` | `int` | `-1` | 每个 `joint` 的自定义 `user` 参数数量。 |
| `nuser_geom` | `int` | `-1` | 每个 `geom` 的自定义 `user` 参数数量。 |
| `nuser_site` | `int` | `-1` | 每个 `site` 的自定义 `user` 参数数量。 |
| `nuser_cam` | `int` | `-1` | 每个 `camera` 的自定义 `user` 参数数量。 |
| `nuser_tendon` | `int` | `-1` | 每条肌腱的自定义 `user` 参数数量。 |
| `nuser_actuator` | `int` | `-1` | 每个执行器的自定义 `user` 参数数量。 |
| `nuser_sensor` | `int` | `-1` | 每个传感器的自定义 `user` 参数数量。 |

`nuser_*` 为 `-1` 时，编译器将该类元素中最长的 `user` 数组长度用作统一容量。这些参数供用户回调及自定义代码使用。

[MuJoCo 3.3.6 XML Reference · size](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#size) · [arena 容量计算](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/user/user_model.cc#L4856-L4888) · [内存单位解析](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L1222-L1308) · [自定义参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#user-parameters)

## 运动学树中的刚体、关节、几何体和站点

本节覆盖 `<worldbody>`、`<body>`、`<inertial>`、`<joint>`、`<freejoint>`、`<geom>` 和 `<site>` 的直接属性。`<worldbody>` 是运动学树的根，坐标系与世界坐标系重合，名称固定为 `world`。它没有属性，不能定义 `<inertial>`、`<joint>` 或 `<freejoint>`。通过嵌套 `<body>` 建立父子关系。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body) · [3.3.6 XML 读取器](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc)

### 共用朝向属性

`<body>`、`<inertial>`、`<geom>`、`<site>` 都接受以下朝向属性。每个坐标系最多指定其中一种。编译器统一转换为单位四元数。 [建模指南中的朝向表示](01_MODELING.md#框架朝向) · [官方共用定义](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#frame-orientations)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `quat` | `real(4)`，`1 0 0 0` | 四元数，按 $(w,x,y,z)$ 排列。编译时归一化。 |
| `axisangle` | `real(4)`，可选 | 前三项为旋转轴，末项为旋转角，单位由 `compiler/angle` 决定。旋转轴在编译时归一化。 |
| `xyaxes` | `real(6)`，可选 | 前三项给出局部 X 轴，后三项给出局部 Y 轴。编译器归一化 X 轴，将 Y 轴正交化并归一化，再用叉积确定 Z 轴。 |
| `zaxis` | `real(3)`，可选 | 给出局部 Z 轴方向。编译器取将 $(0,0,1)$ 转向该方向的最小旋转。 |
| `euler` | `real(3)`，可选 | 三个旋转角按 `compiler/eulerseq` 解释。小写轴表示绕随旋转变化的局部轴旋转，大写轴表示绕固定轴旋转。角度单位由 `compiler/angle` 决定。 |

### `<body>`

`<body>` 定义一个刚体，位姿相对于其父体。未定义关节时，刚体与其父体固定连接。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `name` | `string`，可选 | 刚体名称，可供同一模型中的其他元素引用。 |
| `childclass` | `string`，可选 | 为能使用默认类的后代元素指定默认类。后代元素自身的 `class` 优先，嵌套 `<body>` 或 `<frame>` 的 `childclass` 覆盖外层的设置。 |
| `mocap` | `false` / `true`，默认 `false` | 为真时标记为动作捕捉刚体。仅可用于 `<worldbody>` 的直接子体，且该体必须没有关节。其位姿由运动学从 `mjData.mocap_pos` 和 `mjData.mocap_quat` 读取，可用于输入外部姿态或在交互查看器中拖动该体。 |
| `pos` | `real(3)`，可选，未定义时为 `0 0 0` | 刚体坐标系原点在父坐标系中的位置。 |
| `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 见[共用朝向属性](#共用朝向属性) | 刚体坐标系相对于父坐标系的朝向。 |
| `gravcomp` | `real`，`0` | 作用于质心、方向与重力相反的补偿力，以刚体自身重量为比例。`1` 恰好抵消重力，超过 `1` 则产生净向上的力。 |
| `user` | `real(nuser_body)`，`0 0 ...` | 用户自定义参数，长度由 `size/nuser_body` 控制。 |

### `<body>/<inertial>`

每个刚体可声明一个 `<inertial>`。其坐标系原点在该刚体质心，三个轴为惯性主轴。默认 `compiler/inertiafromgeom="auto"` 只在省略 `<inertial>` 时从几何体推断质量和惯性。设为 `true` 时，几何体推断可覆盖显式惯性。设为 `false` 时禁用推断。`<inertial>` 元素自身要求 `pos` 与 `mass`。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-inertial) · [惯性推断](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#compiler-inertiafromgeom)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `pos` | `real(3)`，必填 | 质心在刚体局部坐标系中的位置。 |
| `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 见[共用朝向属性](#共用朝向属性) | 惯性主轴相对于刚体坐标系的朝向。使用 `fullinertia` 时，由编译器计算主轴，省略朝向属性。 |
| `mass` | `real`，必填 | 刚体质量，须非负。广义坐标下的系统惯性矩阵须正定。 |
| `diaginertia` | `real(3)`，可选 | 惯性主轴系中惯性矩阵对角线上的三个值，依次对应 X、Y、Z 主轴。省略时需给出 `fullinertia`。 |
| `fullinertia` | `real(6)`，可选 | 刚体坐标系下完整对称惯性矩阵的六个独立元素，按 $I_{xx},I_{yy},I_{zz},I_{xy},I_{xz},I_{yz}$ 排列。编译器通过特征分解得到惯性主轴和主惯量。矩阵有非正特征值时编译报错。 |

### `<body>/<joint>`

关节为所属刚体相对于父体定义自由度。同一刚体内的多个关节按声明顺序应用空间变换。`mjData.qpos` 存储各关节的位置表示，`mjData.qvel` 存储相应速度。当模型包含 `free` 或 `ball` 时，四元数用四个分量表示三维旋转，因此两个向量长度不同。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-joint)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `name` | `string`，可选 | 关节名称。 |
| `class` | `string`，可选 | 为未显式指定的属性提供默认值的默认类。 |
| `type` | `free` / `ball` / `slide` / `hinge`，默认 `hinge` | 关节类型，见下表。 |
| `group` | `int`，`0` | 分组标签，查看器可以按组开关关节显示。 |
| `pos` | `real(3)`，`0 0 0` | 关节在所属刚体坐标系中的位置。`free` 忽略此属性，`slide` 仅在显示时使用它。 |
| `axis` | `real(3)`，`0 0 1` | 在所属刚体坐标系中指定 `hinge` 的转轴或 `slide` 的平移方向，编译时归一化，近零向量会使编译失败。`free` 和 `ball` 忽略此属性。 |
| `springdamper` | `real(2)`，`0 0` | 分别为时间常数和阻尼比。两值均为正时，编译器根据参考构型的关节惯性自动求得 `stiffness` 和 `damping`，覆盖单独设置的值。`0 0` 关闭自动设置，其他组合须两值均为正。 |
| `solreflimit` | `real(2)`，`0.02 1` | 关节限位约束的参考加速度参数，采用 `solref` 格式。 |
| `solimplimit` | `real(5)`，`0.9 0.95 0.001 0.5 2` | 关节限位约束的阻抗参数，采用 `solimp` 格式。 |
| `solreffriction` | `real(2)`，`0.02 1` | 干摩擦约束的参考加速度参数，采用 `solref` 格式。干摩擦约束基于速度残差，正值格式的阻尼比和直接格式的刚度不起作用。 |
| `solimpfriction` | `real(5)`，`0.9 0.95 0.001 0.5 2` | 干摩擦约束的阻抗参数，采用 `solimp` 格式。干摩擦约束的位置残差为零，其阻抗取 `solimp` 第一项对应的值。 |
| `stiffness` | `real`，`0` | 关节刚度。正值启用平衡位置由 `springref` 给出的关节弹簧，弹簧力计入被动力。 |
| `range` | `real(2)`，`0 0` | 关节限位。`slide` 给出位移上下限，`hinge` 给出角度上下限，`ball` 给出相对于参考构型的最大旋转角，首项填 `0`。旋转角单位取决于 `compiler/angle`。`free` 无法限位。`compiler/autolimits="false"` 时，设置 `range` 还须显式设置 `limited`。 |
| `limited` | `false` / `true` / `auto`，默认 `auto` | 关闭或启用关节限位。`auto` 模式下，启用 `compiler/autolimits` 且 `range` 不是 `0 0` 时自动启用限位。 |
| `actuatorfrcrange` | `real(2)`，`0 0` | 作用于该关节的执行器合力或合力矩的上下限，仅用于 `hinge`、`slide`。下限须小于上限。`compiler/autolimits="false"` 时，还须显式设置 `actuatorfrclimited`。 |
| `actuatorfrclimited` | `false` / `true` / `auto`，默认 `auto` | 关闭或启用关节级执行器合力限幅，仅用于 `hinge`、`slide`。`auto` 在启用 `compiler/autolimits` 且 `actuatorfrcrange` 不是 `0 0` 时自动开启。 |
| `actuatorgravcomp` | `false` / `true`，默认 `false` | 设为 `true` 时，将该关节的重力补偿计入 `mjData.qfrc_actuator`，因此受已启用的关节级执行器合力限幅约束。默认计入 `mjData.qfrc_passive`。 |
| `margin` | `real`，`0` | 关节距触及限位小于该阈值时激活限位约束。将它与 `solreflimit`、`solimplimit` 配合可构造软限位。 |
| `ref` | `real`，`0` | `slide` 和 `hinge` 的参考位移或角度，保存在 `mjModel.qpos0`。运行时关节施加的相对变换对应当前位置减去参考值。调整参考值不会移动 XML 定义的初始构型。 |
| `springref` | `real`，`0` | 关节弹簧平衡位置或角度。编译器把各关节的弹簧参考值保存到 `mjModel.qpos_spring`，并用该构型计算腱的弹簧参考长度 `mjModel.tendon_lengthspring`。 |
| `armature` | `real`，`0` | 施加到该关节所有自由度上的附加惯性，可表示齿轮传动折算到关节的转子惯量。若转子速度是关节速度的 $g$ 倍，折算惯量为转子惯量的 $g^2$ 倍。 |
| `damping` | `real`，`0` | 与速度线性相关的阻尼，作用于该关节的全部自由度，计入被动力。`Euler` 积分器默认以隐式方式处理关节阻尼。 |
| `frictionloss` | `real`，`0` | 干摩擦损失，由约束求解器计算。正值启用，同一关节的每个自由度取相同值。编译器也允许对 `free` 设置此值。 |
| `user` | `real(nuser_jnt)`，`0 0 ...` | 用户自定义参数，长度由 `size/nuser_jnt` 控制。 |

| `type` | 自由度与约束 |
| --- | --- |
| `free` | 三个平移和三个旋转自由度。只可用于 `<worldbody>` 的直接子体，该体内只能定义这一个关节。`qpos` 包含刚体坐标系在世界中的位置和单位四元数，`qvel` 包含线速度和角速度。 |
| `ball` | 绕 `pos` 的三个旋转自由度。以单位四元数 `1 0 0 0` 表示参考构型。可与 `slide` 同属一个刚体，但同一刚体不能再有 `ball` 或 `hinge`。 |
| `slide` | 沿 `axis` 的一个平移自由度。 |
| `hinge` | 绕穿过 `pos` 的 `axis` 的一个旋转自由度。 |

[求解器参数](01_MODELING.md#约束求解器参数) · [关节执行器合力限幅](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#force-limits) · [关节用户参数](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#size-nuser-jnt)

### `<body>/<freejoint>`

`<freejoint>` 创建 `type="free"` 的关节，避免继承 `<default>` 中的关节设置。`stiffness`、`damping`、`frictionloss` 和 `armature` 均为零。保存模型为 XML 时写成常规的 `<joint type="free">`。3.3.6 的文档开头只列了 `name` 和 `group`，后文及 schema 均列有 `align`。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-freejoint) · [3.3.6 schema](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L270)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `name` | `string`，可选 | 关节名称。 |
| `group` | `int`，`0` | 分组标签，可按组切换关节显示。 |
| `align` | `false` / `true` / `auto`，默认 `auto` | 只适用于有自由关节且没有子刚体的刚体。`true` 使刚体坐标系及自由关节对齐惯性坐标系，令 $6\times6$ 惯性矩阵对角化并减小偏置力。`false` 禁用对齐，`auto` 跟随 `compiler/alignfree`，该全局参数默认 `false`。对齐会改变关节状态的表示，先前按旧坐标系保存的 `qpos`、`qvel`（例如关键帧）可能失效。XML 保存对齐后的位姿，省略 `align`。 |

### `<body>/<geom>`

`<geom>` 刚性附着到所属刚体，负责显示与碰撞。编译器还可用符合 `compiler/inertiagrouprange` 的几何体推断刚体质量与惯性。`<worldbody>` 下的几何体仍可用于显示和碰撞，其质量和惯性无需推断。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-geom)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `name` | `string`，可选 | 几何体名称。 |
| `class` | `string`，可选 | 为未显式指定的属性提供默认值的默认类。 |
| `type` | `plane` / `hfield` / `sphere` / `capsule` / `ellipsoid` / `cylinder` / `box` / `mesh` / `sdf`，默认 `sphere` | 几何体类型，与 `size` 的关系见下表。 |
| `contype` | `int`，`1` | 动态接触筛选使用的 32 位类型位掩码。一侧 `contype` 与另一侧 `conaffinity` 的按位与非零，或交换双方后按位与非零时，两者通过这项筛选。 |
| `conaffinity` | `int`，`1` | 动态接触筛选使用的 32 位亲和掩码，与 `contype` 配对。 |
| `condim` | `int`，`3` | 接触维数。`1` 只有法向，表示无摩擦接触。`3` 另加两个切向滑动摩擦维度。`4` 在此基础上加入绕法向的扭转摩擦。`6` 再加入绕两个切向轴的滚动摩擦。动态接触在双方 `priority` 相同时取最大维数，优先级不同时取较高一方的维数。 |
| `group` | `int`，`0` | 分组标签。编译时 `compiler/inertiagrouprange` 按它筛选惯性贡献。查看器按组切换显示，默认显示 `0`、`1`、`2`。 |
| `priority` | `int`，`0` | 动态接触的几何体优先级。两侧不同则采用高优先级方的 `condim`、`friction`、`solref`、`solimp`。两侧相同则按各属性的混合规则处理。`margin` 和 `gap` 分别取两侧最大值。 |
| `size` | `real(3)`，`0 0 0` | 尺寸。输入项数和各项含义随 `type`、`fromto` 和资产引用变化。零默认值对需要正半径或半尺寸的形状无效。 |
| `material` | `string`，可选 | 引用渲染材质。`mesh` 未指定材质时，可使用网格资产自带的材质。引用同一材质的元素共享其属性。 |
| `rgba` | `real(4)`，`0.5 0.5 0.5 1` | 颜色和不透明度。值与内部默认值不同时，覆盖材质的 RGBA，材质的其余属性仍生效。 |
| `friction` | `real(3)`，`1 0.005 0.0001` | 依次为滑动、扭转和滚动摩擦参数。滑动参数用于两个切向方向，滚动参数用于绕两个切向轴旋转。动态接触在两侧优先级相同时逐项取最大值，优先级不同时用高优先级几何体的值。 |
| `mass` | `real`，可选 | 显式指定该几何体的质量。编译器忽略 `density`，用形状和质量反推均匀密度，以计算惯性。几何体质量和惯性仅用于编译时推断，运行时使用刚体的质量与惯性。 |
| `density` | `real`，`1000` | 未指定 `mass` 时，用均匀密度和几何形状推算质量与惯性。`shellinertia="false"` 时为体密度。基本形状启用 `shellinertia` 后为面密度。 |
| `shellinertia` | `false` / `true`，默认 `false` | 对基本几何形状，`true` 表示质量集中在表面。网格表面惯性由 `asset/mesh/inertia="shell"` 指定。 |
| `solmix` | `real`，`1` | 双方优先级相同时，混合 `solref`、`solimp` 的相对权重。任一方的 `solref` 使用直接格式时，`solref` 改为逐项取最小值。 |
| `solref` | `real(2)`，`0.02 1` | 接触约束参考加速度参数。正值格式为时间常数与阻尼比，直接格式为负号表示的刚度与阻尼。 |
| `solimp` | `real(5)`，`0.9 0.95 0.001 0.5 2` | 接触约束阻抗参数，依次为零残差阻抗、达到过渡宽度时的阻抗、过渡宽度、相对拐点位置及样条幂次。 |
| `margin` | `real`，`0` | 几何表面有符号距离小于 `margin` 时生成接触记录。距离小于 `margin - gap` 时接触才激活，由约束求解器处理。 |
| `gap` | `real`，`0` | `gap` 为正时，距离落在 `margin - gap` 与 `margin` 之间的接触可记录到 `mjData.contact` 供自定义计算，但不产生接触力。 |
| `fromto` | `real(6)`，可选 | 两个局部三维端点，仅用于 `capsule`、`cylinder`、`ellipsoid`、`box`。中点给出几何体原点，端点距离给出沿轴长度，横向半尺寸或半径取 `size` 第一项。请省略 `pos` 和朝向属性。端点顺序及编译限制见下文。 |
| `pos` | `real(3)`，`0 0 0` | 几何体坐标系原点在所属刚体坐标系中的位置。 |
| `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 见[共用朝向属性](#共用朝向属性) | 几何体坐标系的局部朝向。 |
| `hfield` | `string`，`type="hfield"` 时必填 | 引用高度场资产。仅 `hfield` 类型可设置此属性。位置和朝向由几何体坐标系给出。 |
| `mesh` | `string`，`type="mesh"` 或 `type="sdf"` 时必填 | 引用网格资产。`sphere`、`capsule`、`cylinder`、`ellipsoid` 或 `box` 也可引用网格进行拟合，由 `compiler/fitaabb` 选择使用轴对齐包围盒或等效惯性盒。拟合得到的基本形状在编译后的模型中无需保留对原网格的引用。 |
| `fitscale` | `real`，`1` | 仅用于从网格拟合基本几何形状，对拟合结果的所有尺寸统一缩放。 |
| `fluidshape` | `none` / `ellipsoid`，默认 `none` | `ellipsoid` 启用基于几何体椭球近似的流体相互作用模型，禁用所属刚体基于惯性尺寸的流体模型。 |
| `fluidcoef` | `real(5)`，`0.5 0.25 1.5 1.0 1.0` | 椭球流体模型的无量纲系数，依次为钝体阻力、细长体阻力、角阻力、Kutta 升力及 Magnus 升力。 |
| `user` | `real(nuser_geom)`，`0 0 ...` | 用户自定义参数，长度由 `size/nuser_geom` 控制。 |

| `type` | `size` 的用法 |
| --- | --- |
| `plane` | X 半尺寸、Y 半尺寸、渲染网格间距。X 或 Y 半尺寸为零时，该方向在显示中无限延伸。碰撞检测始终将平面视为无限，局部 Z 轴为法向，+Z 指向自由空间。只能挂在世界体或其静态子体。 |
| `hfield` | 使用高度场资产尺寸。只能挂在世界体或其静态子体。 |
| `sphere` | 一个半径，以几何体原点为球心。 |
| `capsule` | 半径与圆柱段半长，轴沿局部 Z。使用 `fromto` 时只需提供半径，两端点限定圆柱段，两端还各有一个半球。 |
| `ellipsoid` | 沿局部 X、Y、Z 的三条半轴。使用 `fromto` 时只需给出横向半轴，轴向半长为端点距离的一半。 |
| `cylinder` | 半径与半高，轴沿局部 Z。使用 `fromto` 时只需提供半径，端点给出圆柱两端的中心。 |
| `box` | 沿局部 X、Y、Z 的三个半尺寸。使用 `fromto` 时只需给出横向半尺寸，轴向半长为端点距离的一半。 |
| `mesh` | 取网格资产尺寸，忽略 `size`。编译器将网格居中、对齐时产生的位置与朝向偏移合成到几何体位姿中。 |
| `sdf` | 有符号距离场。使用插件生成的网格表示外形，编译器以网格尺寸设置 `size`。 |

3.3.6 的 XML 参考称 `fromto` 的局部 +Z 轴从第一点指向第二点，且其余位置属性会被忽略。该版本编译器实际取第一点减第二点作为 +Z 的方向，且拒绝将 `fromto` 与任何非零 `pos` 合用。`<site>` 与 `<geom>` 的实现一致。用 3.3.6 编译 `fromto="0 0 0 0 0 1"`，局部 +Z 在所属坐标系中指向 −Z。使用网格拟合基本形状时，编译器也拒绝同时设置 `fromto`。 [官方 `fromto`](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-geom-fromto) · [3.3.6 编译器](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/user/user_objects.cc#L3586-L3641) · [+Z 旋转实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/user/user_util.cc#L395)

`condim` 的元素条目只提到取最大值。上表依照同版《建模》的接触参数规则和实现，补充了两侧 `priority` 不同时的行为。显式 `<contact>/<pair>` 使用其自身的接触参数。 [接触参数](01_MODELING.md#接触参数) · [3.3.6 接触参数实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_collision_driver.c#L1288) · [SDF 示例](https://github.com/google-deepmind/mujoco/tree/3.3.6/model/plugin/sdf)

### `<body>/<site>`

`<site>` 是随所属刚体移动的局部坐标标记。它可作为传感器安装点、空间腱的途经点或执行器滑块曲柄传动的参考点。其形状用于显示，也限定接触传感器 `<touch>` 的感受区。站点不参与碰撞、质量和惯性计算。 [官方条目](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-site)

| 属性 | 类型与默认值 | 释义 |
| --- | --- | --- |
| `name` | `string`，可选 | 站点名称。 |
| `class` | `string`，可选 | 为未显式指定的属性提供默认值的默认类。 |
| `type` | `sphere` / `capsule` / `ellipsoid` / `cylinder` / `box`，默认 `sphere` | 站点形状，用于显示及接触传感器 `<touch>` 的感受区。 |
| `group` | `int`，`0` | 分组标签，查看器可按组开关站点显示。 |
| `material` | `string`，可选 | 引用决定站点外观的材质。 |
| `rgba` | `real(4)`，`0.5 0.5 0.5 1` | 颜色和不透明度。值与内部默认值不同时覆盖材质的 RGBA。 |
| `size` | `real(3)`，`0.005 0.005 0.005` | 形状尺寸，各输入项按对应 `geom/type` 解释。 |
| `fromto` | `real(6)`，可选 | 两个局部三维端点，仅用于 `capsule`、`cylinder`、`ellipsoid`、`box`，给出位置、朝向和轴向尺寸。端点中点为原点，使用 `geom/fromto` 的端点顺序及尺寸规则。请省略 `pos` 和朝向属性。 |
| `pos` | `real(3)`，`0 0 0` | 站点坐标系原点在所属刚体坐标系中的位置。 |
| `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 见[共用朝向属性](#共用朝向属性) | 站点坐标系的局部朝向。 |
| `user` | `real(nuser_site)`，`0 0 ...` | 用户自定义参数，长度由 `size/nuser_site` 控制。 |

## `<camera>`

相机在局部 $-Z$ 方向取景，$+X$ 向右，$+Y$ 向上。世界体上的 `fixed` 相机固定在世界坐标系中，挂到普通刚体上可随刚体移动。 [相机属性](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-camera)

| 属性 | 类型和默认值 | 说明 |
| --- | --- | --- |
| `name` | 可选字符串 | 相机名称 |
| `class` | 可选字符串 | 选用默认类 |
| `mode` | `fixed`、`track`、`trackcom`、`targetbody`、`targetbodycom`，默认 `fixed` | `fixed` 固定在所属刚体的局部坐标系。`track` 保持相机的世界朝向，并跟随所属刚体平移。`trackcom` 改为跟随所属子树的质心。后两种目标模式固定相机的局部位置，朝向目标刚体原点或其子树质心 |
| `target` | 可选字符串 | 在两个目标模式下必填，指定目标刚体名称 |
| `orthographic` | 布尔值，默认 `false` | `true` 使用正交投影，默认使用透视投影 |
| `fovy` | 实数，默认 `45` | 透视相机的垂直视场角，单位为度。正交相机使用长度单位表示垂直视野 |
| `resolution` | `int(2)`，默认 `1 1` | 顺序为宽、高，单位为像素。实际渲染尺寸由渲染上下文确定 |
| `focal` | `real(2)`，默认 `0 0` | 两轴焦距，使用长度单位，与显式 `fovy` 互斥 |
| `focalpixel` | 原文写作 `int(2)`，默认 `0 0` | 以像素为单位的两轴焦距。优先于 `focal`。3.3.6 实测可读取并保留小数像素 |
| `principal` | `real(2)`，默认 `0 0` | 主点相对相机中心的两轴偏移，使用长度单位，与显式 `fovy` 互斥 |
| `principalpixel` | 原文写作 `int(2)`，默认 `0 0` | 以像素表示主点偏移。优先于 `principal`。3.3.6 实测可读取并保留小数像素 |
| `sensorsize` | `real(2)`，默认 `0 0` | 标定传感器尺寸，使用长度单位。使用时指定 `resolution` 和焦距，并省略 `fovy` |
| `ipd` | 实数，默认 `0.068` | 立体渲染的瞳距。左右视点沿局部 X 轴各移半个瞳距 |
| `pos` | `real(3)`，默认 `0 0 0` | 相机在所属局部坐标系中的位置 |
| `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 分别为实数 4、4、6、3、3 元组，缺省朝向为单位四元数 | 五种朝向表示择一。`xyaxes` 的两轴分别对应图像中的右方和上方 |
| `user` | `real(nuser_cam)`，默认全零 | 应用可读取的自定义数据 |

[3.3.6 相机属性读取实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L1879) · [官方朝向规则](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#frame-orientations)

## `<light>`

灯光的位置与方向取决于所属刚体和 `mode`。默认渲染使用 OpenGL Phong 光照和阴影映射。某些光源类型或属性只在支持相应光照模型的渲染器中生效。 [灯光属性](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-light)

| 属性 | 类型和默认值 | 说明 |
| --- | --- | --- |
| `name`、`class` | 可选字符串 | 名称及选用的默认类 |
| `mode`、`target` | 与相机相同 | 决定世界坐标下的光源位置与照射目标 |
| `type` | `spot`、`directional`、`point`、`image`，默认 `spot` | 光源类型。3.3.6 默认原生渲染器支持 `spot` 和 `directional` |
| `directional` | 布尔值，默认 `false` | 旧属性。未指定 `type` 时，`true` 等价于选择 `directional` 类型 |
| `castshadow` | 布尔值，默认 `true` | 启用阴影。每个投影光源需要额外的场景绘制 |
| `active` | 布尔值，默认 `true` | 光源当前是否生效，可在运行时切换 |
| `pos` | `real(3)`，默认 `0 0 0` | 局部光源位置 |
| `dir` | `real(3)`，默认 `0 0 -1` | 局部照射方向 |
| `diffuse` | `real(3)`，默认 `0.7 0.7 0.7` | Phong 漫反射颜色 |
| `texture` | 可选字符串 | 图像照明使用的纹理 |
| `intensity` | 实数，默认 `0.0` | 物理光照模型使用的发光强度，单位为坎德拉 |
| `ambient` | `real(3)`，默认 `0 0 0` | Phong 环境光颜色 |
| `specular` | `real(3)`，默认 `0.3 0.3 0.3` | Phong 镜面反射颜色 |
| `range` | 实数，默认 `10.0` | 聚光灯的有效照射距离 |
| `bulbradius` | 实数，默认 `0.02` | 聚光灯光源半径，可影响支持它的渲染器中的阴影软硬 |
| `attenuation` | `real(3)`，默认 `1 0 0` | Phong 光照的常数、线性和二次衰减系数，默认不衰减 |
| `cutoff` | 实数，默认 `45` | 聚光灯截止角，单位为度 |
| `exponent` | 实数，默认 `10` | 聚光灯截止边缘的集中程度 |

## `<default>`：默认属性类

默认类可以嵌套。子类继承其父类的模板属性，再覆盖自己声明的部分。顶层类始终存在，省略名称时为 `main`。实际元素的显式属性覆盖类模板。同一对象没有显式 `class` 时，使用生效的 `childclass`，否则使用顶层类。某些属性需要保持未定义才能触发编译器自动推断。在父类将这类属性设为有值后，子类无法将它恢复成未定义。 [官方默认类说明](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#default-settings)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `class` | string，嵌套时必填 | 默认类名称，必须在模型的默认类之间唯一。实际元素可通过此名称选用该类。 |

每个模板子元素只设置该类的默认值，不会实例化网格、关节或其他模型对象。可用属性以本页[附录的默认类路径](#默认类-default)为准，属性语义查对应的实际元素。

| 模板子元素 | 属性语义与使用限制 |
| --- | --- |
| `mesh` | 支持 `scale`、`maxhullvert`、`inertia`，见下方网格资产。3.3.6 原文段落未完整列出它们，此处采用该版本 schema。 |
| `material` | 使用材质资产属性的子集。可给颜色、纹理名和渲染参数设默认值，模板本身没有资产名。 |
| `joint`、`geom`、`site`、`camera`、`light` | 附录中列出的每个字段均沿用实际元素的同名属性语义。模板不接收实例专用字段。 |
| `pair`、`equality`、`tendon` | 分别预设[显式接触对](#contact-pair-zh)、[等式约束](#equality-common-zh)和[肌腱](#tendon-spatial-zh)的同名属性。几何体引用、约束关联对象及肌腱路径由实际元素提供。 |
| `general`、`motor`、`position`、`velocity`、`intvelocity`、`damper`、`cylinder`、`muscle`、`adhesion` | 附录中列出的字段沿用[执行器](#actuator-general-zh)实际元素的同名属性。同一个类内共用一个执行器模板。快捷元素会重写其中部分底层参数。建议一个类只用一种执行器快捷形式，并在实例中沿用同种形式。 |

## `<asset>`：可引用的资产

资产定义保存供模型元素引用的数据。依赖外部文件的资产可用 `content_type` 显式指定媒体类型。该值优先于扩展名，仅在从文件加载时生效。 [官方资产说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset)

### `<asset>/<mesh>`

网格由三角面构成。可以通过二进制 STL、OBJ、定制 MSH 或直接在 XML 中给出几何数据。普通网格接触采用凸包，显示使用原网格。引用它的 `geom` 决定放置位置和朝向，也可将基本几何体拟合到网格。 [官方网格说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset-mesh)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 引用名。从文件加载且省略该值时，使用去掉目录和扩展名后的文件名。 |
| `class` | string，可选 | 指定为未显式设置的网格参数提供默认值的类。可继承字段见 `default/mesh`。 |
| `content_type` | string，可选 | 显式选择文件格式，支持 `model/vnd.mujoco.msh`、`model/obj`、`model/stl`。 |
| `file` | string，可选 | 网格文件。路径按 `compiler/meshdir` 规则解析。直接输入顶点时省略文件，内置网格和插件网格按其专用规则提供数据。 |
| `vertex` | real(3*nvert)，可选 | 每个顶点的三维坐标。显式顶点与文件中的顶点数据不能同时指定。 |
| `normal` | real(3*nvert)，可选 | 每个顶点的三维法向量，数量须与顶点一致。编译器自动归一化。 |
| `texcoord` | real(2*nvert)，可选 | 每个顶点的二维 UV 坐标，原文指定分量范围为 0 到 1。显式 UV 优先于自动生成。STL 不存储 UV。 |
| `face` | int(3*nface)，可选 | 每组三个从 0 开始的顶点索引，按逆时针次序组成三角面。 |
| `refpos` | real(3)，默认 `0 0 0` | 网格顶点的参考原点，从顶点位置中减去该向量。 |
| `refquat` | real(4)，默认 `1 0 0 0` | 网格的参考朝向。编译器先归一化，再用四元数的共轭旋转顶点及法向量。 |
| `scale` | real(3)，默认 `1 1 1` | 分别缩放三个坐标轴的顶点数据，负值会沿对应轴翻转网格。 |
| `smoothnormal` | `false` / `true`，默认 `false` | 未提供法向量时，`true` 按面面积加权平均顶点相邻面的法向量，`false` 排除与平均方向夹角较大的面，以保留锐边。 |
| `maxhullvert` | int，默认 `-1` | 限制凸包的顶点数。正值须大于 3，`-1` 表示不限。 |
| `inertia` | `convex` / `exact` / `legacy` / `shell`，默认 `legacy` | 从几何推断质量和惯量时使用。`convex` 按均匀密度的凸包计算。`exact` 要求朝向正确且封闭的网格，可精确处理凹形体。`legacy` 可能高估凹形网格体积。`shell` 按均匀面密度计算。 |
| `builtin` | string，可选 | 选择编译器提供的参数化网格类型。保存为 XML 时会转为显式顶点。类型和参数顺序见 [官方内置网格表](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset-mesh-builtin)。 |
| `params` | real(nparam)，可选 | 内置网格生成参数。长度和各分量语义由 `builtin` 类型决定。 |
| `material` | string，可选 | 网格引用的备用材质。引用此网格的 `geom` 未指定自身材质时使用。 |

### `<asset>/<mesh>/<plugin>` 与 `<config>`

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `plugin` | string，条件必填 | 插件标识符，用于隐式创建插件实例。该元素至少须指定 `plugin` 或 `instance`。 |
| `instance` | string，条件必填 | 引用模型中显式命名的插件实例。 |
| `config/@key` | string，官方标记为可选 | 插件定义的配置项名称。 |
| `config/@value` | string，官方标记为可选 | 对应配置项的文本值，允许的格式由插件定义。 |

### `<asset>/<hfield>`

高度场数据可以来自 PNG、专用二进制文件或 XML 内联矩阵。编译时数据归一化到 `[0, 1]`。由程序在运行时填入的数据须自行归一化。引用它的 `geom` 决定位置和朝向，资产的 `size` 决定尺寸。高度场与平面或另一高度场之间不生成接触。 [官方高度场说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset-hfield)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 引用名。省略且有文件时，从文件名去掉路径和扩展名取名。 |
| `content_type` | string，可选 | 支持 `image/png` 与 `image/vnd.mujoco.hfield`，显式值覆盖扩展名。 |
| `file` | string，可选 | PNG 用灰度表示高程，白高黑低。二进制文件为两个 int32（行数、列数）后接按行存储的 float32 高程。从文件加载时 `nrow` 和 `ncol` 不得为非零值。 |
| `nrow` | int，默认 `0` | 内联或运行时生成数据的行数。用文件时由文件推断。 |
| `ncol` | int，默认 `0` | 内联或运行时生成数据的列数。用文件时由文件推断。 |
| `size` | real(4)，必填 | 依次为局部 X、Y 半尺寸，沿局部 +Z 的最大高程和沿 −Z 的基底深度。基底为零高程处提供厚度。 |
| `elevation` | real(nrow*ncol)，可选 | 按行排列的高程。减最小值后，若极差非零则除以极差。内联省略时初始值为零。 |

<a id="asset-skin-zh"></a>

### `<asset>/<skin>` 与 `<bone>`

`asset/skin` 是兼容路径，新模型使用 `deformable/skin`。同样的蒙皮参数及骨骼绑定语义见下表。骨骼引用普通 MuJoCo 刚体。 [官方蒙皮说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#deformable-skin)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 蒙皮名称。 |
| `file` | string，可选 | 按 `compiler/meshdir` 规则定位 SKN 文件。省略时用 XML 提供蒙皮数据。 |
| `material` | string，可选 | 蒙皮材质名。使用纹理时应给出显式 UV。 |
| `rgba` | real(4)，默认 `0.5 0.5 0.5 1` | 蒙皮颜色及透明度。与内部默认值不同时，优先于材质的颜色。 |
| `inflate` | real，默认 `0` | 更新顶点时沿顶点法向偏移的距离。 |
| `vertex` | real(3*nvert)，可选 | 绑定姿态下各顶点的世界坐标。 |
| `texcoord` | real(2*nvert)，可选 | 每个顶点的 UV，分量在 0 到 1 之间。蒙皮没有几何体的自动 UV 生成机制。 |
| `face` | int(3*nface)，可选 | 每组三个从 0 开始的顶点索引。 |
| `group` | int，默认 `0` | 蒙皮分组。可供自定义标签使用，也供查看器按组开关显示。 |
| `bone/@body` | string，必填 | 作为骨骼的刚体名。 |
| `bone/@bindpos` | real(3)，必填 | 绑定姿态下刚体在世界坐标系中的位置。 |
| `bone/@bindquat` | real(4)，必填 | 绑定姿态下刚体在世界坐标系中的朝向。 |
| `bone/@vertid` | int(nvert)，必填 | 骨骼影响的顶点索引，与 `vertweight` 一一对应。每个顶点至少受一根骨骼影响。 |
| `bone/@vertweight` | real(nvert)，必填 | 对应顶点的权重。允许负值，同一顶点的全部骨骼权重之和必须为正。 |

### `<asset>/<texture>`

二维纹理通常按 UV 映射。立方体纹理包覆物体，天空盒则使用同类数据绘制背景。 [官方纹理说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset-texture)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，条件必填 | 纹理引用名。单文件可从文件名派生，只有天空盒允许最终名称为空。 |
| `type` | `2d` / `cube` / `skybox`，默认 `cube` | 选择二维映射、立方体映射或天空盒。 |
| `colorspace` | `auto` / `linear` / `sRGB`，默认 `auto` | 指定纹理色彩空间。`auto` 从文件读取，文件未声明时按 `linear` 处理。 |
| `content_type` | string，可选 | 显式指定文件媒体类型，支持 `image/png`、`image/ktx`、`image/vnd.mujoco.texture`。 |
| `file` | string，可选 | `builtin="none"` 时从单个文件加载纹理。路径按 `compiler/texturedir` 规则解析。 |
| `gridsize` | int(2)，默认 `1 1` | 单图提取立方体或天空盒时的行列数，均须为正且乘积不超过 12。网格单元须为正方形。`1 1` 表示六面共用同一张图。 |
| `gridlayout` | string，默认 `............` | 多格图中按行指定每格对应的面，字符为 `R L U D F B .`，点表示跳过。字符串长度等于行列乘积，同一面重复时取最后定义。缺失面由 `rgb1` 填充。 |
| `fileright` | string，可选 | 右面文件，局部 +X。只有未指定 `file` 且 `builtin="none"` 时使用各面文件。 |
| `fileleft` | string，可选 | 左面文件，局部 −X。 |
| `fileup` | string，可选 | 上面文件，局部 +Y。 |
| `filedown` | string，可选 | 下面文件，局部 −Y。 |
| `filefront` | string，可选 | 前面文件，局部 +Z。 |
| `fileback` | string，可选 | 后面文件，局部 −Z。天空盒绘制时另绕 +X 旋转 90°。 |
| `builtin` | `none` / `gradient` / `checker` / `flat`，默认 `none` | 选择文件加载、渐变、棋盘格或纯色程序纹理。 |
| `rgb1` | real(3)，默认 `0.8 0.8 0.8` | 第一组程序纹理颜色，也用于填补未指定的立方体或天空盒面。 |
| `rgb2` | real(3)，默认 `0.5 0.5 0.5` | 第二组程序纹理颜色。 |
| `mark` | `none` / `edge` / `cross` / `random`，默认 `none` | 选择无标记、边线、十字或随机像素标记。 |
| `markrgb` | real(3)，默认 `0 0 0` | 程序纹理标记颜色。 |
| `random` | real，默认 `0.01` | `mark="random"` 时每个像素被标记的概率，使用固定随机种子。 |
| `width` | int，默认 `0` | 程序纹理的像素列数。 |
| `height` | int，默认 `0` | 程序纹理的像素行数。立方体纹理和天空盒忽略此值，生成的总高度为 `width` 的 6 倍。 |
| `hflip` | `false` / `true`，默认 `false` | 水平翻转文件图像，不影响程序纹理。 |
| `vflip` | `false` / `true`，默认 `false` | 垂直翻转文件图像，不影响程序纹理。 |
| `nchannel` | int，默认 `3` | 指定纹理图像通道数，也可用于读取单通道图像或四通道 RGBA。 |

### `<asset>/<material>` 与 `<layer>`

材质可由几何体、站点、肌腱和蒙皮引用。本版内置渲染器未实现 PBR 材质效果，相关参数可供外部渲染器使用。 [官方材质说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset-material)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，必填 | 材质引用名。 |
| `class` | string，可选 | 为未显式设置的材质属性提供默认值的类。 |
| `texture` | string，可选 | 引用一张提供 RGB 的纹理资产。需要多种纹理时使用 `layer`，两种写法不能混用。 |
| `texrepeat` | real(2)，默认 `1 1` | 二维纹理沿两个方向的重复次数。重复范围由 `texuniform` 决定。 |
| `texuniform` | `false` / `true`，默认 `false` | 对二维纹理，`false` 按物体尺寸计算重复次数，`true` 按单位长度计算。对立方体纹理，`true` 先映射到单位物体，再随物体缩放。 |
| `emission` | real，默认 `0` | 自发光强度。OpenGL 自发光 RGB 取材质 RGB 乘以该值。 |
| `specular` | real，默认 `0.5` | OpenGL 镜面反射的 RGB 强度，取值 0 到 1。 |
| `shininess` | real，默认 `0.5` | 取值 0 到 1，传给 OpenGL 前乘 128。值越大镜面高光越集中。 |
| `reflectance` | real，默认 `0` | 取值 0 到 1。原生渲染器仅绘制模型中首个满足条件的反射几何体，支持平面和盒体，盒体仅局部 +Z 面反射。 |
| `metallic` | real，默认 `-1` | 外部 PBR 渲染器可将非负值乘以金属度纹理采样，得到最终金属度。 |
| `roughness` | real，默认 `-1` | 外部 PBR 渲染器可将非负值乘以粗糙度纹理采样，得到最终粗糙度。 |
| `rgba` | real(4)，默认 `1 1 1 1` | 颜色和透明度，与纹理颜色逐分量相乘。引用元素自身或其默认类给出的颜色优先，其余材质属性仍适用。 |
| `layer/@texture` | string，必填 | 此纹理层所引用的纹理资产名。 |
| `layer/@role` | string，必填 | 定义通道含义。`rgb`、`normal` 和 `orm` 各 3 通道，`rgba` 和 `emissive` 各 4 通道，`occlusion`、`roughness`、`metallic` 和 `opacity` 各 1 通道。`orm` 按遮蔽、粗糙度、金属度存放。`emissive` 第四通道为曝光权重。 |

### `<asset>/<model>`

加载供 `body/attach` 引用的 MJCF 子模型。 [官方子模型说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#asset-model)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 子模型引用名。省略时使用子文件根元素的模型名称。 |
| `file` | string，必填 | 有效的 MJCF 模型文件。 |
| `content_type` | string，可选 | 文件媒体类型，本版仅支持 `text/xml`。 |

## `<contact>`：接触对与碰撞排除

`<contact>` 本身没有属性。它可显式指定需要检查的几何体对，也可按刚体排除动态生成的候选碰撞对。 [官方接触参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#contact)

<a id="contact-pair-zh"></a>

### `<contact>/<pair>`

显式定义需检查碰撞的几何体对。接触参数取自该元素及其默认类，跳过两侧 `geom` 的接触参数混合规则。各向异性的切向摩擦或滚动摩擦只能用显式接触对指定。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 接触对名称。 |
| `class` | string，可选 | 为未设置的接触参数提供默认值的类。 |
| `geom1` | string，必填 | 第一个几何体名称。 |
| `geom2` | string，必填 | 第二个几何体名称。接触力方向以接触记录中从第一几何体指向第二几何体为约定，两侧实际施力大小相等、方向相反。 |
| `condim` | int，默认 `3` | 接触维数。`1` 只有法向力，`3` 增加两维滑动摩擦，`4` 再增加绕法向的扭转摩擦，`6` 再增加两维滚动摩擦。 |
| `friction` | real(5)，默认 `1 1 0.005 0.0001 0.0001` | 依次为两维切向滑动摩擦、扭转摩擦和两维滚动摩擦。同类的两项取不同值可表达各向异性。解析器允许少于五项，未填项沿用默认值。 |
| `solref` | real(2)，默认 `0.02 1` | 接触约束参考加速度参数。标准格式用时间常数和阻尼比，直接格式用负号表示刚度和阻尼。 |
| `solreffriction` | real(2)，默认 `0 0` | 摩擦维度的参考加速度参数。`0 0` 沿用 `solref`，独立配置仅对椭圆摩擦锥生效。摩擦维度的位置残差为零，标准格式的第二项和直接格式的第一项分别不参与计算。 |
| `solimp` | real(5)，默认 `0.9 0.95 0.001 0.5 2` | 接触约束的阻抗曲线参数，依次为起始阻抗、末端阻抗、过渡宽度、中点和幂指数。 |
| `gap` | real，默认 `0` | 正值可在 `margin - gap` 与 `margin` 之间保留非活动接触。记录在 `mjData.contact` 中，但求解器不施加对应的接触力。 |
| `margin` | real，默认 `0` | 检测距离阈值。几何体间距低于该值时可生成接触记录，求解器的激活阈值为 `margin - gap`。 |

### `<contact>/<exclude>`

按刚体排除动态候选碰撞。两刚体直接持有的几何体之间的组合都受此规则约束，子刚体须按其自身名称另行指定。显式 `pair` 独立指定检查的几何体对。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 排除对名称。 |
| `body1` | string，必填 | 第一个刚体名称。 |
| `body2` | string，必填 | 第二个刚体名称。 |

## `<equality>`：等式约束

`<equality>` 本身没有属性。各子元素以软约束方式对位置、朝向、关节或肌腱坐标等施加条件。`equality/distance` 已在 MuJoCo 2.2.2 中移除。 [官方等式约束参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#equality) · [约束求解器参数](https://mujoco.readthedocs.io/en/3.3.6/modeling.html#solver-parameters)

### `<equality>/<connect>`

使两个刚体的指定点重合，作用类似运动学树外的球关节。用 `body1` 和 `anchor` 指定刚体写法，可省略 `body2`。也可指定一对 site。刚体写法以 `mjModel.qpos0` 为参考构型，site 写法允许两点初始分离，求解器会尝试使其靠拢。

<a id="equality-common-zh"></a>

本表前五项也适用于其余四种等式约束。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 等式约束名称。 |
| `class` | string，可选 | 为未设置的属性提供默认值的类。 |
| `active` | `false` / `true`，默认 `true` | 约束初始是否启用。模型保存于 `mjModel.eq_active0`，创建或重置数据时初始化 `mjData.eq_active`，后者可在运行时修改。 |
| `solref` | real(2)，默认 `0.02 1` | 等式约束参考加速度参数，与接触对使用同一参数格式。 |
| `solimp` | real(5)，默认 `0.9 0.95 0.001 0.5 2` | 等式约束的阻抗曲线参数，与接触对使用同一参数格式。 |
| `body1` | string，条件必填 | 第一个刚体名称。使用刚体写法时与 `anchor` 一起指定。 |
| `body2` | string，可选 | 第二个刚体名称，刚体写法省略时取世界刚体。 |
| `anchor` | real(3)，条件必填 | 连接点在 `body1` 局部坐标系中的坐标。编译器用参考构型计算 `body2` 上与其重合的点。 |
| `site1` | string，条件必填 | 第一个刚体上的 site 名称。使用 site 写法时两项须同时指定。运行时修改 `mjModel.site_pos` 可移动连接点，该写法不从 `mjModel.eq_data` 读取锚点。 |
| `site2` | string，条件必填 | 第二个刚体上的 site 名称，与 `site1` 成对使用。 |

### `<equality>/<weld>`

以软约束固定两个刚体的相对位置和朝向。刚体写法必须指定 `body1`。site 写法必须成对指定 `site1` 和 `site2`，使二者的坐标系对齐。通用属性 `name`、`class`、`active`、`solref`、`solimp` 见[等式约束共用释义](#equality-common-zh)。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `body1` | string，条件必填 | 第一个刚体名称，采用刚体写法时必填。 |
| `body2` | string，可选 | 第二个刚体名称，刚体写法省略时取世界刚体。可通过 `mjData.eq_active` 临时启停焊接。 |
| `relpose` | real(7)，默认 `0 1 0 0 0 0 0` | `body2` 相对于 `body1` 的位姿，前三项为位置，后四项为四元数。四元数部分全零表示使用 `mjModel.qpos0` 对应的相对位姿。 |
| `anchor` | real(3)，默认 `0 0 0` | 焊接点在 `body2` 局部坐标系中的位置。显式给出有效 `relpose` 时，通过该相对位姿计算 `body1` 上的对应点。 |
| `site1` | string，条件必填 | 第一个刚体上的 site 名称，与 `site2` 成对使用。运行时更改 `mjModel.site_pos` 和 `mjModel.site_quat` 会改变焊接目标。该写法在 `mjModel.eq_data` 中只读取 `torquescale`。 |
| `site2` | string，条件必填 | 第二个刚体上的 site 名称，约束将其位置和朝向与 `site1` 对齐。 |
| `torquescale` | real，默认 `1` | 角度残差的缩放系数，量纲为长度。值越大，旋转偏差相对于平移偏差的权重越高。设为零时只约束点的位置，作用类似 `connect`。 |

### `<equality>/<joint>`

用四次多项式约束两个标量关节坐标，只接受 `slide` 和 `hinge`。通用属性 `name`、`class`、`active`、`solref`、`solimp` 见[等式约束共用释义](#equality-common-zh)。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `joint1` | string，必填 | 第一个关节名称，对应多项式所约束的坐标 $y$。 |
| `joint2` | string，可选 | 第二个关节名称，对应自变量 $x$。省略时取 $x=x_0$。 |
| `polycoef` | real(5)，默认 `0 1 0 0 0` | 按常数项到四次项排列的系数 $a_0,\ldots,a_4$。两侧坐标以其参考值为基准。 |

$$
y-y_0 = a_0 + a_1(x-x_0) + a_2(x-x_0)^2 + a_3(x-x_0)^3 + a_4(x-x_0)^4
$$

省略 `joint2` 时，约束目标为 $y=y_0+a_0$。

### `<equality>/<tendon>`

将同一四次多项式应用到两条肌腱的长度，参考值取模型参考构型下的肌腱长度。通用属性 `name`、`class`、`active`、`solref`、`solimp` 见[等式约束共用释义](#equality-common-zh)。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `tendon1` | string，必填 | 第一条肌腱名称，其长度对应公式中的 $y$。 |
| `tendon2` | string，可选 | 第二条肌腱名称，其长度对应 $x$。省略时，目标为第一条肌腱的参考长度加 $a_0$。 |
| `polycoef` | real(5)，默认 `0 1 0 0 0` | 长度耦合的多项式系数，采用 `equality/joint` 的顺序和公式。 |

### `<equality>/<flex>`

将可变形体每条边的长度约束在各自的初始值，以保持形状。每条边产生一个标量约束。通用属性 `name`、`class`、`active`、`solref`、`solimp` 见[等式约束共用释义](#equality-common-zh)。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `flex` | string，必填 | 需要约束边长的 flex 名称。 |

## `<tendon>`：肌腱坐标与路径

肌腱把关节构型映射为标量长度。长度及其对关节位置的梯度用于传力和求解约束。空间肌腱按几何路径计算长度，固定肌腱按关节坐标的线性组合计算。 [官方参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#tendon)

<a id="tendon-spatial-zh"></a>

### `<tendon>/<spatial>`

每条路径分支以 site 为首尾。绕行几何体之间要有 site，绕行由最短路径决定。可用 pulley 开始新分支。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 肌腱的引用名称。 |
| `class` | string，可选 | 为未显式指定的字段选取默认类。 |
| `group` | int，默认 `0` | 自定义分组，也可供查看器按组开关显示。 |
| `limited` | `false` / `true` / `auto`，默认 `auto` | 启用长度限制。开启 `compiler/autolimits` 时，`auto` 按是否给出 `range` 决定。 |
| `actuatorfrclimited` | `false` / `true` / `auto`，默认 `auto` | 启用作用于该肌腱的执行器合力限幅。开启 `autolimits` 时，`auto` 按是否给出 `actuatorfrcrange` 决定。 |
| `range` | real(2)，默认 `0 0` | 长度允许区间。关闭 `autolimits` 时，给出区间须同时声明 `limited`。 |
| `actuatorfrcrange` | real(2)，默认 `0 0` | 执行器合力区间，下界不大于 0，上界不小于 0。关闭 `autolimits` 时须同时声明 `actuatorfrclimited`。 |
| `solreflimit` | real(2) | 长度限位的参考加速度参数，采用 `solref` 格式。 |
| `solimplimit` | real(5) | 长度限位的阻抗曲线，采用 `solimp` 格式。 |
| `solreffriction` | real(2) | 干摩擦约束的参考加速度参数。 |
| `solimpfriction` | real(5) | 干摩擦约束的阻抗参数。 |
| `frictionloss` | real，默认 `0` | 干摩擦力的大小，正值启用。 |
| `springlength` | real(2)，默认 `-1 -1` | 单值为弹簧静长，`-1` 从 `mjModel.qpos0` 推断。两个非递减值表示无弹簧力的区间，区间外以最近端点为静长。固定肌腱若需设置接近 `-1` 的实际静长，应避开该保留值。 |
| `width` | real，默认 `0.003` | 仅用于显示的横截面半径，绕行障碍物的部分绘制时更细。 |
| `material` | string，可选 | 选择显示用材质。 |
| `margin` | real，默认 `0` | 距区间边界小于该裕量时提前启用限位，求解器使用减去裕量后的距离计算阻抗。 |
| `stiffness` | real，默认 `0` | 正值产生与相对静长的位移成正比的弹簧力。 |
| `damping` | real，默认 `0` | 正值产生与长度变化率成正比、方向相反的阻尼力。Euler 不对这项阻尼作隐式积分。 |
| `armature` | real，默认 `0` | 与肌腱长度变化相关的惯量。正值 $m$ 增加动能 $mv^2/2$，其中 $v$ 为肌腱速度。随位置改变的肌腱雅可比还会引入附加偏置力。 |
| `rgba` | real(4)，默认 `0.5 0.5 0.5 1` | 显示颜色和透明度，区别于内部默认值时覆盖材质的对应颜色。 |
| `user` | real(nuser_tendon)，默认补零 | 用户自定义数据。 |

| 路径子元素 | 属性 | 中文释义 |
| --- | --- | --- |
| `spatial/site` | `site` | string，必填。路径通过的 site 名称。 |
| `spatial/geom` | `geom` | string，必填。绕行障碍物名称，支持球和圆柱。路径求解视圆柱轴向为无限长。 |
| `spatial/geom` | `sidesite` | string，可选。优先选择更靠近该 site 的绕行侧。若 site 在障碍物内部，则改为穿过该几何体。 |
| `spatial/pulley` | `divisor` | real，必填。新分支的长度除以该值再计入总长度。无 pulley 时默认单分支除数为 1。 |

### `<tendon>/<fixed>`

长度 $L$ 为标量关节坐标的加权和 $L=\sum_i c_i q_i$。`name`、`class`、`group`、`limited`、`actuatorfrclimited`、`range`、`actuatorfrcrange`、`solreflimit`、`solimplimit`、`solreffriction`、`solimpfriction`、`frictionloss`、`springlength`、`margin`、`stiffness`、`damping`、`armature` 和 `user` 沿用[空间肌腱的同名属性](#tendon-spatial-zh)。

| `fixed/joint` 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `joint` | string，必填 | 引用 `slide` 或 `hinge` 标量关节。 |
| `coef` | real，必填 | 上式中该关节的权重 $c_i$。 |

## `<actuator>`：执行器

执行器接收一个标量控制量，经过可选的激活动力学及力生成模型，再经传动映射到广义力。不同传动的尺度受 `gear` 影响。快捷元素编译成底层 `general` 参数。 [官方参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#actuator)

<a id="actuator-general-zh"></a>

### `<actuator>/<general>`

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 执行器的引用名称。 |
| `class` | string，可选 | 为省略的字段提供默认类。 |
| `group` | int，默认 `0` | 自定义分组，可供查看器和选项按组操作。 |
| `ctrllimited` | `false` / `true` / `auto`，默认 `auto` | 限制控制输入。可由 `option/flag/clampctrl` 全局关闭。 |
| `forcelimited` | 同上 | 限制本执行器产生的标量输出力。 |
| `actlimited` | 同上 | 限制内部激活状态。 |
| `ctrlrange` | real(2)，默认 `0 0` | 控制限幅范围，启用时下界须小于上界。 |
| `forcerange` | real(2)，默认 `0 0` | 标量输出力的上下界，下界不得大于上界。 |
| `actrange` | real(2)，默认 `0 0` | 激活状态的上下界，下界不得大于上界。 |
| `lengthrange` | real(2)，默认 `0 0` | 传动长度可行区间，可用于计算肌肉操作区间等。与运行时控制、力或激活限幅不同。 |
| `gear` | real(6)，默认 `1 0 0 0 0 0` | 缩放传动长度、力臂、速度与力。标量传动用第一项，三维传动则按类型解释分量。 |
| `cranklength` | real，默认 `0` | 滑块曲柄的连杆长度。启用该传动时必须为正。 |
| `user` | real(nuser_actuator)，默认补零 | 用户自定义数据。 |
| `joint` | string，条件指定 | 引用关节。对 hinge/slide，长度是坐标乘 `gear[0]`。对 ball，前三项给出子坐标系中的旋转轴，长度由角轴向量的投影得到，越过 π 时会回绕。对 free，前三项为世界平移轴，后三项为子坐标系的旋转轴，长度恒为零。 |
| `jointinparent` | string，条件指定 | 同关节传动，但 ball/free 的旋转方向以父坐标系表达。 |
| `tendon` | string，条件指定 | 引用空间或固定肌腱，传动长度为肌腱长度乘以 `gear[0]`。 |
| `slidersite` | string，滑块曲柄时必填 | 滑块与连杆的连接处，滑动方向沿此 site 的局部 Z 轴。 |
| `cranksite` | string，条件指定 | 曲柄与连杆的连接处。与 `slidersite` 和正的 `cranklength` 一起确定传动。 |
| `site` | string，条件指定 | 在 site 施加力和力矩。六项 `gear` 给出平移和转动轴。未指定 `refsite` 时各轴在本 site 坐标系下定义，长度恒为零。 |
| `refsite` | string，可选 | 使用 site 传动时的参考 site。长度为相对帧差与 `gear` 的内积，可用于控制末端的平移或旋转。单用前三项或后三项可保持明确的量纲。 |
| `body` | string，条件指定 | 沿目标刚体所属接触的法线施力，传动长度恒为零。 |
| `actdim` | int，默认 `-1` | 激活状态维数，`-1` 按动力学类型推导。用户自定义动力学可使用大于 1 的维数，此时最后一项用于生成力。 |
| `dyntype` | 枚举，默认 `none` | `none` 无内部状态，`integrator` 积分控制输入，`filter` 和 `filterexact` 为一阶滤波并分别用数值与精确积分，`muscle` 使用肌肉动力学，`user` 调用自定义回调。 |
| `gaintype` | 枚举，默认 `fixed` | `fixed` 使用常数增益，`affine` 用长度与速度的仿射函数，`muscle` 使用肌肉增益模型，`user` 调用自定义回调。 |
| `biastype` | 枚举，默认 `none` | `none` 无偏置，`affine` 为长度与速度的仿射函数，`muscle` 使用肌肉偏置模型，`user` 调用自定义回调。 |
| `dynprm` | real(10)，默认首项 `1`、其余 `0` | 激活动力学参数。滤波类型使用首项作为时间常数，肌肉或自定义类型按各自规则读取。 |
| `gainprm` | real(10)，默认首项 `1`、其余 `0` | 增益参数。`fixed` 使用首项，`affine` 使用前三项，分别为常数、长度系数和速度系数。 |
| `biasprm` | real(10)，默认补零 | 偏置参数。`affine` 使用前三项，分别为常数、长度系数和速度系数。 |
| `actearly` | `false` / `true`，默认 `false` | 计算力时使用下一步激活值，缩短控制到加速度的一个时间步延迟。 |

上述三类限幅设为 `auto` 时，`compiler/autolimits` 根据相应区间是否指定来启用。关闭 `autolimits` 后，显式给出范围也须显式声明对应的限幅开关。选定一种主传动目标，`refsite` 和 `slidersite` 只是相应传动的辅助字段。

### 执行器快捷元素与插件

下表的**通用字段**沿用 [general 字段](#actuator-general-zh)。各行的完整可用字段集见[执行器 schema 索引](#执行器-actuator)，其中不支持的字段须省略。快捷元素的专有属性及与通用语义的差异见后表。

| 元素 | 功能与通用字段差异 |
| --- | --- |
| `motor` | 直接把标量控制输入作为标量力，再经传动映射。 |
| `position` | 指令为目标传动长度，按位置误差反馈。可通过 `timeconst` 滤波。 |
| `velocity` | 指令为目标传动速度，由速度误差产生力。 |
| `intvelocity` | 积分控制速度得到目标位置，使用激活限幅限制累积位置。 |
| `damper` | 主动阻尼输出 $-k_v v u$。控制范围必填且两端非负。 |
| `cylinder` | 使用滤波后的控制量和缸面积计算作用力，可叠加仿射偏置。 |
| `muscle` | 肌肉激活动力学和力–长度–速度关系，通常通过肌腱传动。 |
| `adhesion` | 将控制量乘 `gain` 得到总黏附力，平均分配到目标刚体所属的接触。目标 `body` 必填，`ctrlrange` 必须指定且非负。 |
| `plugin` | 通过 `plugin` 标识符隐式实例化，或通过 `instance` 引用显式实例。若 `dyntype` 非 `none`，额外激活量排在插件激活量之后。内置 `actrange` 不限制插件自有激活量。 |

| 元素 | 专有属性 | 类型、默认值与中文释义 |
| --- | --- | --- |
| `position`、`intvelocity` | `kp` | real，默认 `1`。位置反馈增益。 |
| `position`、`intvelocity` | `kv` | real，默认 `0`。速度阻尼系数。 |
| `position`、`intvelocity` | `dampratio` | real，默认 `0`。通过参考构型的等效质量将阻尼比折算为阻尼系数。与 `kv` 互斥。 |
| `position` | `timeconst` | real，默认 `0`。正值启用精确积分的一阶滤波，零关闭滤波。 |
| `position`、`intvelocity` | `inheritrange` | real，默认 `0`，即关闭。正值将有范围的关节或肌腱传动区间以其中点为中心缩放。`position` 设置 `ctrlrange`，`intvelocity` 设置 `actrange`，各自与显式对应范围互斥。 |
| `velocity`、`damper` | `kv` | real，默认 `1`。`velocity` 的速度反馈增益，或 `damper` 的非负阻尼系数。 |
| `cylinder` | `timeconst` | real，默认 `1`。激活动力学的一阶时间常数。 |
| `cylinder` | `area` | real，默认 `1`。缸截面积，作为执行器增益。 |
| `cylinder` | `diameter` | real，可选。用直径计算截面积，同时给出 `area` 时以直径为准。 |
| `cylinder` | `bias` | real(3)，默认 `0 0 0`。复制到仿射偏置参数。 |
| `muscle` | `timeconst` | real(2)，默认 `0.01 0.04`。激活和去激活的时间常数。 |
| `muscle` | `tausmooth` | real，默认 `0`。两种时间常数之间的平滑过渡宽度，以控制量为单位，须非负。 |
| `muscle` | `range` | real(2)，默认 `0.75 1.05`。以最适长度 $L_0$ 为单位的操作长度区间。 |
| `muscle` | `force` | real，默认 `-1`。静息长度下的峰值主动拉力，负值交给编译器估算。 |
| `muscle` | `scale` | real，默认 `200`。当 `force` 为负时，峰值力取该值除以 `mjModel.actuator_acc0`。 |
| `muscle` | `lmin`、`lmax` | real，分别默认 `0.5`、`1.6`。归一化力曲线的长度下界和上界，以 $L_0$ 为单位。 |
| `muscle` | `vmax` | real，默认 `1.5`。主动肌力降至零的缩短速度，以 $L_0$ 每秒为单位。 |
| `muscle` | `fpmax` | real，默认 `1.3`。`lmax` 处被动力相对于峰值静息力的比例。 |
| `muscle` | `fvmax` | real，默认 `1.2`。伸长速度饱和时的主动肌力相对于峰值静息力的比例。 |
| `adhesion` | `gain` | real，默认 `1`。单位控制输入对应的总黏附力。 |
| `plugin` | `plugin`、`instance` | string，按实例化方式选择，分别填写插件标识符和显式实例名称。 |
| `plugin/config` | `key`、`value` | string。配置键和文本值，由插件定义含义。 |

## `<sensor>`：传感器

输出拼接在 `mjData.sensordata` 中，总长度为 `mjModel.nsensordata`。各传感器的偏移和维数查 `sensor_adr`、`sensor_dim`。除专门说明外，下面的通用字段适用于[传感器 schema 索引](#传感器-sensor)中列出这些字段的元素。 [官方参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#sensor)

| 通用属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 传感器引用名称。 |
| `noise` | real，默认 `0` | 保存给用户使用的噪声标准差，3.3.6 引擎不会自动加噪。 |
| `cutoff` | real，默认 `0` | 普通数值输出的截断幅值，0 表示关闭。单位轴和四元数保持归一化。碰撞查询、接触传感器有不同含义，见下文。 |
| `user` | real(nuser_sensor)，默认补零 | 用户自定义数据。 |

### 站点、关节、肌腱和执行器

下表所列对象字段为必填的名称引用。坐标、速度和力均在传感器所针对的对象空间内读出。

| 元素 | 对象字段 | 测量内容 |
| --- | --- | --- |
| `touch` | `site` | 合计区域内与 site 所属刚体相关的接触法向力。允许按法线回投来判断软接触是否落在区域内。 |
| `accelerometer` | `site` | site 局部坐标系中的三维线加速度，包含重力项。 |
| `velocimeter` | `site` | site 局部坐标系中的三维线速度。 |
| `gyro` | `site` | site 局部坐标系中的三维角速度。 |
| `force` | `site` | 子刚体与父刚体之间的相互作用力，在 site 坐标系中表达。 |
| `torque` | `site` | 子刚体与父刚体之间的相互作用力矩，在 site 坐标系中表达。 |
| `magnetometer` | `site` | 将 `option/magnetic` 指定的全局磁场旋转到 site 坐标系。 |
| `rangefinder` | `site` | 沿 site 局部 +Z 发射射线的距离，无交点返回 −1。忽略与 site 同刚体的几何体和完全透明的几何体。 |
| `camprojection` | `site`、`camera` | 前者给出投影点，后者给出投影相机。输出二维像素坐标，画幅外的结果也可返回。 |
| `jointpos` | `joint` | 标量滑动或铰链关节的位置或角度。 |
| `jointvel` | `joint` | 标量关节的速度。 |
| `tendonpos` | `tendon` | 肌腱长度。 |
| `tendonvel` | `tendon` | 肌腱长度变化率。 |
| `actuatorpos` | `actuator` | 执行器传动长度。 |
| `actuatorvel` | `actuator` | 执行器传动速度。 |
| `actuatorfrc` | `actuator` | 单个执行器标量输出力，尚未乘以传动力臂。 |
| `jointactuatorfrc` | `joint` | 作用在标量关节上的执行器广义合力。 |
| `tendonactuatorfrc` | `tendon` | 作用在该肌腱上的执行器合力。 |
| `ballquat` | `joint` | 球关节的单位四元数。 |
| `ballangvel` | `joint` | 球关节的三维角速度。 |
| `jointlimitpos`、`jointlimitvel`、`jointlimitfrc` | `joint` | 关节限位约束的有符号位置残差、速度残差或约束力。约束不活动时输出零。 |
| `tendonlimitpos`、`tendonlimitvel`、`tendonlimitfrc` | `tendon` | 肌腱长度限位的有符号位置残差、速度残差或约束力。约束不活动时输出零。 |

### 空间帧、子树和全局量

帧传感器用 `objtype` 指定对象类型并用 `objname` 指定名称，两者必填。类型可选 `body`（惯性帧）、`xbody`（刚体常规帧）、`geom`、`site`、`camera`。支持参考帧的元素可同时设置 `reftype` 和 `refname`，类型同上。省略这两项则以世界帧为参考。

| 元素 | 输出及其他字段 |
| --- | --- |
| `framepos` | 三维位置，可相对参考帧表达。 |
| `framequat` | 四元数朝向，可相对参考帧表达。 |
| `framexaxis`、`frameyaxis`、`framezaxis` | 指定的局部坐标轴在参考帧中的单位方向。 |
| `framelinvel`、`frameangvel` | 三维线速度或角速度，可相对参考帧表达。 |
| `framelinacc`、`frameangacc` | 世界坐标下的三维线加速度或角加速度。schema 不含参考帧字段。 |
| `subtreecom`、`subtreelinvel`、`subtreeangmom` | 由必填的 `body` 指定运动学子树根，依次测量子树质心位置、质心线速度或绕质心的角动量。 |
| `insidesite` | 用 `objtype` 和 `objname` 选择被测点所对应的对象帧，用 `site` 定义检测体积。点在其内时输出 1，否则输出 0。 |
| `e_potential`、`e_kinetic`、`clock` | 分别输出系统势能、动能或仿真时间。只有通用字段。 |

### 几何距离和接触

`distance`、`normal`、`fromto` 直接计算两表面间最小有符号距离，独立于动力学碰撞筛选。每侧须指定 `geom1` 或 `body1`、`geom2` 或 `body2`，均为名称字符串。同侧选刚体时遍历其几何体，取距离最小的一对。`cutoff` 默认 0，表示查询距离上界。将其设为正值可查询分离表面。未找到满足条件的几何对时，`distance` 返回 `cutoff`，`normal` 与 `fromto` 分别返回三维和六维零向量。正常情况下，`normal` 返回由第一表面指向第二表面的方向，`fromto` 给出世界坐标下的两个端点。

`contact` 从动力学管线中已进入约束求解的接触提取固定长度数据。法线通常由筛选的第一侧指向第二侧，筛选条件无法区分方向时沿用接触记录方向。每个输出槽布局相同。普通抽取的缺失槽补零。`netforce` 的空结果仍可能写入世界坐标轴作为法线和切向占位，用 `found` 判断是否匹配。 [官方接触传感器参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#sensor-contact) · [3.3.6 实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_sensor.c#L1038-L1077)

| 接触传感器属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `geom1`、`geom2` | string，可选 | 按参与接触的几何体筛选第一或第二侧。 |
| `body1`、`body2` | string，可选 | 按接触几何体所属刚体筛选第一或第二侧。 |
| `subtree1`、`subtree2` | string，可选 | 按以该刚体为根的子树筛选第一或第二侧。每侧最多使用一种对象筛选。 |
| `site` | string，可选 | 匹配 site 体积内的接触位置，可与第二侧对象筛选合用。全不指定则匹配所有符合条件的接触。 |
| `num` | int，默认 `1` | 输出槽数。 |
| `data` | 枚举序列，默认 `found` | 按 `found force torque dist pos normal tangent` 顺序选取字段。依次是匹配数或空槽标记、接触帧力和力矩、距离、世界位置、世界法线和第一切向。多项按上述顺序拼接。 |
| `reduce` | 枚举，默认 `none` | `none` 按内部数组顺序，`mindist` 按距离升序，`maxforce` 按力范数降序，`netforce` 在力加权质心生成一个合成接触，以世界帧表示合力和等效力矩。 |
| `cutoff` | 忽略 | 此传感器不使用截断值。 |

3.3.6 的文档虽列出 `contact/@noise` 与 `contact/@user`，该版本的读取器会拒绝两者，详见附录中的 †。

### 触觉与自定义传感器

| 元素 | 专用字段 | 中文释义 |
| --- | --- | --- |
| `tactile` | `geom` | string，必填。触觉传感器依附的几何体。仅 SDF 几何体与其发生的接触会产生输出。 |
| `tactile` | `mesh` | string，必填。网格顶点提供采样位置，顶点在所选几何体帧中解释。每个顶点输出压力和两维切向速度。 |
| `user` | `objtype`、`objname` | 可选，分别为目标对象类型和名称。可使用可命名的模型对象类型，省略类型为 `mjOBJ_UNKNOWN`。 |
| `user` | `datatype` | `real` / `positive` / `axis` / `quaternion`，默认 `real`。分别声明实数、非负数值、单位轴和单位四元数。`positive` 可为多分量，启用截断时只逐项应用上界。 |
| `user` | `needstage` | `pos` / `vel` / `acc`，默认 `acc`。调用 `mjcb_sensor` 之前必须完成的计算阶段。 |
| `user` | `dim` | int，必填。输出标量数。 |
| `plugin` | `plugin`、`instance` | string，分别用于隐式实例化和引用显式实例。 |
| `plugin` | `objtype`、`objname` | 指定被测对象的类型和名称，由插件解释用途。 |
| `plugin` | `reftype`、`refname` | 指定参考对象的类型和名称，由插件解释用途。 |
| `plugin/config` | `key`、`value` | 插件配置项名称与文本值。 |

## 运动学树扩展、线缆和可变形体

本节补充基本刚体、关节、几何体、站点、相机和灯光之外的运动学树子元素。编译期展开的 `attach`、`composite` 和 `flexcomp`，可在编译后的模型中表现为多个普通元素。 [官方参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body)

### 子模型挂载和插件

| 元素 | 属性 | 类型与释义 |
| --- | --- | --- |
| `body/attach` | `model` | string，必填。已在 `asset/model` 注册的子模型。 |
| `body/attach` | `body` | string，可选。选择子模型内的刚体及其子树。省略时，在新 frame 中挂载子模型世界刚体的内容。 |
| `body/attach` | `prefix` | string，必填。附加到导入元素名称前，避免同名冲突。 |
| `body/plugin`、`body/geom/plugin`、`body/composite/plugin`、`body/flexcomp/plugin` | `plugin`、`instance` | string。分别填写隐式实例的插件标识符，或引用显式实例的名称。插件必须具备相应对象所需的能力，具体作用取决于插件实现。 |
| 上述 `plugin/config` | `key`、`value` | string。插件配置项与文本值。 |

### `<body>/<composite>`

3.3.6 支持 `cable`，用于生成球关节连接的线缆链。生成器采用内部默认值，不应用普通默认类或父刚体的 `childclass`。原文部分子元素仍举已退役的 composite 类型作为例子。线缆建模另见 [插件与可变形建模](07_PLUGINS.md)。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `prefix` | string，可选 | 自动生成元素的命名前缀。模型含多段线缆时用于避免同名。 |
| `type` | `cable`，必填 | 一维线缆链，分段几何体可选 `cylinder`、`capsule` 或 `box`。 |
| `count` | int(3) | 程序生成时指定各轴采样数，未填写的分量为 1。一维线缆使用首项。显式 `vertex` 可直接定义点。 |
| `offset` | real(3)，默认 `0 0 0` | 首段刚体相对于父刚体的局部偏移。 |
| `vertex` | real(3*nvert)，可选 | 直接提供线缆路径顶点的世界坐标。 |
| `initial` | `free` / `ball` / `none` | 首端连接方式，依次为自由关节、球关节和无自由度。 |
| `curve` | string(3)，可选 | 按 X、Y、Z 指定线缆参数曲线，可使用 `s`、`cos(s)`、`sin(s)`。 |
| `size` | 三分量，可选 | 程序曲线中线性项的尺度、三角函数的振幅及其参数频率系数。 |
| `quat` | real(4)，默认 `1 0 0 0` | 在父刚体坐标系中旋转首段刚体帧。 |

| 子元素 | 属性与释义 |
| --- | --- |
| `composite/joint` | `kind="main"` 选择自动生成的主关节组。`solreffix`、`solimpfix` 为生成的关节等式约束设置求解参数，在生成模型包含该约束时使用。 |
| `composite/joint` | `group`、`stiffness`、`damping`、`armature`、`type`、`axis`、`limited`、`range`、`margin`、`solreflimit`、`solimplimit`、`frictionloss`、`solreffriction`、`solimpfriction` 沿用[关节属性](#bodyjoint)语义，供生成器设置对应关节。 |
| `composite/geom` | `type`、`contype`、`conaffinity`、`condim`、`group`、`priority`、`size`、`material`、`rgba`、`friction`、`mass`、`density`、`solmix`、`solref`、`solimp`、`margin`、`gap` 沿用[几何体属性](#bodygeom)语义。 |
| `composite/site` | `group`、`size`、`material`、`rgba` 沿用[站点属性](#bodysite)语义。 |
| `composite/skin` | `texcoord` 默认 `false`，控制生成 UV。`material`、`group`、`rgba` 设置材质、分组和颜色。`inflate` 默认为 0，设定顶点沿法线的偏移。`subgrid` 默认为 0，在旧二维网格或布料模型中设定细分线数量。此路径保留历史字段，不能为本版 `cable` 生成蒙皮。 |

### `<body>/<flexcomp>`

由简洁描述生成 `flex`、关联刚体和必要的关节。手动绑定顶点与已有刚体时，改用下文的 `deformable/flex`。 [官方参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-flexcomp)

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，必填 | 生成的 flex 名称及自动生成刚体的命名前缀。 |
| `type` | 枚举，默认 `grid` | `grid` 生成规则网格，`box`、`cylinder`、`ellipsoid` 按对应外形生成，`disc` 用于二维圆盘，`circle` 用于一维环。`mesh` 导入表面网格，`gmsh` 导入受支持的 Gmsh 网格，`direct` 直接输入点和单元。 |
| `dim` | int，默认 `2` | 维数 1、2、3 分别对应胶囊、三角形、四面体单元。部分生成类型自带维数。 |
| `dof` | `full` / `radial` / `trilinear`，默认 `full` | 分别为每点三维平移、每点单一径向自由度、包围盒八角三线性插值。径向方案需要浮动父刚体提供整体自由运动。三线性方案每角三维平移，共 24 个自由度，与顶点数无关。 |
| `count` | int(3)，默认 `10 10 10` | 程序生成时各轴点数。 |
| `spacing` | real(3)，默认 `0.02 0.02 0.02` | 各轴点间距。应与碰撞半径搭配，避免长期重叠。 |
| `point` | real(3*npoint)，可选 | `direct` 类型的三维点坐标。 |
| `element` | int 数组，可选 | `direct` 类型的拓扑，每个单元读取 `dim+1` 个从 0 起算的点索引。 |
| `texcoord` | real(2*npoint)，可选 | 逐点 UV。可给没有自动生成 UV 的类型补充纹理坐标。 |
| `mass` | real，默认 `1` | 每个自动生成刚体的质量取该值除以总点数。固定部分点不会重新分配其余刚体的质量。 |
| `inertiabox` | real，默认 `0.005` | 用等效小盒计算各生成刚体的对角惯量。 |
| `file` | string，可选 | 网格路径。Gmsh 支持 4.1 或 2.2 的 ASCII 和二进制文件，节点须在同一个块中，只支持元素类型 1、2、4，维数由文件推断。表面网格也可使用资产网格格式，旧 MuJoCo MSH 格式除外。 |
| `rigid` | `false` / `true`，默认 `false` | 固定所有点到父刚体，省去生成可移动刚体。 |
| `pos` | real(3)，默认 `0 0 0` | 整体在父帧下的平移。 |
| `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 共用朝向属性 | 整体在父帧下的旋转，按[共用朝向属性](#共用朝向属性)选择一种写法。 |
| `scale` | real(3)，默认 `1 1 1` | 显式点坐标经位姿变换后的逐轴缩放。 |
| `origin` | real(3)，默认 `0 0 0` | OBJ 表面生成体网格时连接每个三角面的起点。仅凸形表面可保证构造良好。 |
| `radius`、`material`、`rgba`、`group`、`flatskin` | 传入生成的 flex | 依次设置接触半径、材质、颜色、显示分组及平面着色，见[手动 flex 定义](#deformable-flex-zh)。 |

| 子元素 | 属性与释义 |
| --- | --- |
| `flexcomp/contact` | 将[通用 flex 接触字段](#flex-contact-zh)传给生成的 flex。 |
| `flexcomp/edge` | `equality` 默认 `false`，为真时添加 flex 边长等式约束。`solref`、`solimp` 传给该约束。`stiffness`、`damping` 传给生成的 flex 边。 |
| `flexcomp/elasticity` | `young`、`poisson`、`damping`、`thickness`、`elastic2d` 传给[生成的 flex 弹性模型](#flex-elasticity-zh)。 |
| `flexcomp/pin` | `id` 是零基固定点编号，`range` 是起止编号对。类型为 `grid` 时还可用 `grid` 指定每个点的网格坐标，或用 `gridrange` 指定每段的最小和最大多维坐标。 |

## `<deformable>`：显式可变形体和蒙皮

<a id="deformable-flex-zh"></a>

### `<deformable>/<flex>`

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `name` | string，可选 | 可变形体的引用名称。 |
| `dim` | int，默认 `2` | 单元维数 1、2、3。 |
| `radius` | real，默认 `0.005` | 影响碰撞和显示的单元半径。一维和二维须为正，三维可为零。 |
| `body` | string 数组，必填 | 每个顶点归属的刚体名称，或只给一个名称使所有顶点附着同一刚体。后者在碰撞上可表示非凸刚性网格。 |
| `vertex` | real(3*nvert)，可选 | 各顶点在对应刚体帧中的坐标。省略则位于各自刚体帧原点。 |
| `element` | int((dim+1)*nelem)，必填 | 每个单元的零基顶点索引。单元内不得重复，二维按逆时针顺序，三维由编译器调整方向。 |
| `texcoord` | real 数组，可选 | UV 坐标。省略则不映射材质纹理。 |
| `elemtexcoord` | int((dim+1)*nelem)，可选 | 每个单元所引用的 UV 索引。省略时按顶点取 UV。 |
| `node` | string(nnode)，可选 | 关联各自由度节点的刚体名称。与顶点在插值参数化中可有不同角色。 |
| `material` | string，可选 | 引用显示材质。 |
| `rgba` | real(4)，默认 `0.5 0.5 0.5 1` | 颜色和透明度，偏离内部默认值时优先于材质颜色。 |
| `group` | int，默认 `0` | 显示分组，也可作自定义标签。 |
| `flatskin` | `false` / `true`，默认 `false` | 开启二维或三维蒙皮的平面着色，以显示锐边。 |

<a id="flex-contact-zh"></a>

### `<flex>/<contact>`

`contype`、`conaffinity`、`condim`、`priority`、`friction`、`solmix`、`solref`、`solimp`、`margin`、`gap` 沿用[几何体接触属性](#bodygeom)语义。以下字段适用于 flex 自身。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `internal` | bool，默认 `false` | 生成防相邻单元互穿或翻转的内部接触，使用一维无摩擦约束。 |
| `selfcollide` | 枚举，默认 `auto` | `none` 关闭自碰，`narrow` 逐对进行窄相检查，`bvh` 用包围体层级，`sap` 用扫描裁剪。`auto` 对一维和二维用 `sap`，三维用 `bvh`。 |
| `vertcollide` | bool，默认 `false` | 启用时在顶点增加同半径球形碰撞体。 |
| `activelayers` | int，默认 `1` | 三维 flex 可参与碰撞的层数，从最外层开始计数。 |
| `passive` | bool，默认 `false` | 实验性功能。通过被动弹簧–阻尼力处理接触，不建立求解器接触约束，且无摩擦。 |

### `<flex>/<edge>`

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `stiffness` | real，默认 `0` | 边弹簧刚度，仅支持一维 flex。 |
| `damping` | real，默认 `0` | 各边的被动阻尼。 |

<a id="flex-elasticity-zh"></a>

### `<flex>/<elasticity>`

采用 Saint Venant–Kirchhoff 弹性模型和分片线性有限元，适用于有限转动、小应变。

| 属性 | 类型与默认值 | 中文释义 |
| --- | --- | --- |
| `young` | real，默认 `0` | 杨氏模量，量纲为压力。 |
| `poisson` | real，默认 `0` | 泊松比，范围为 `[0, 0.5)`，越接近 0.5 则越难压缩。 |
| `damping` | real，默认 `0` | Rayleigh 阻尼系数，量纲为时间，将刚度矩阵缩放得到阻尼矩阵。 |
| `thickness` | real，默认 `-1` | 二维壳厚，影响拉伸刚度。可独立于碰撞半径设置。 |
| `elastic2d` | 枚举，默认 `none` | 二维被动力中的弹性贡献，`none`、`bend`、`stretch`、`both` 分别表示无、仅弯曲、仅拉伸或两者。3.3.6 含固定点的二维 flex 不支持弯曲刚度。 |

### `<deformable>/<skin>` 与 `<bone>`

蒙皮只参与渲染。此处是推荐路径。`skin` 的 `name`、`file`、`material`、`rgba`、`inflate`、`vertex`、`texcoord`、`face`、`group`，以及 `bone` 的 `body`、`bindpos`、`bindquat`、`vertid`、`vertweight`，沿用上文[蒙皮参数表](#asset-skin-zh)中的类型、默认值和语义。

## `<visual>`、`<statistic>`：可视化与模型统计

`visual` 对应 `MjModel.vis`，其全局设置与单个 geom/material 等对象设置分管不同属性；只有开启相应显示功能时，装饰对象的设置才可见。`visual` 本身无属性。以下类型、默认值对应 3.3.6 官方 XML Reference。

### `mujoco/visual/global`：全局显示

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`cameraid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7891) | `int` | `-1` | 初始相机 ID；`-1` 为自由相机，模型相机 ID 可用 `mj_name2id` 查找。 |
| [`orthographic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7897) | `[false, true]` | `false` | 自由相机是否使用正交投影；会改变 `fovy` 的单位。 |
| [`fovy`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7903) | `real` | `45` | 自由相机垂直视场；透视时为度，不受 `compiler/angle` 影响；正交时为长度。水平视场按画面纵横比计算，正交模式通常需缩小默认 45。 |
| [`ipd`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7914) | `real` | `0.068` | 自由相机立体渲染瞳距，左右视点各偏移一半。 |
| [`azimuth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7920) | `real` | `90` | 自由相机初始方位角，单位度；0 对应朝 +X 看，90 对应朝 +Y 看。目标由 `statistic/center` 决定。 |
| [`elevation`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7929) | `real` | `-45` | 自由相机初始俯仰角；负数将相机抬到水平面以上，正数相反。观察距离由 `statistic/extent` 决定。 |
| [`linewidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7938) | `real` | `1` | OpenGL 线宽，影响线框显示。 |
| [`glow`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7943) | `real` | `0.3` | 被选中 body 的所有 geom 在 emission 上增加的量，用于高亮。 |
| [`realtime`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7949) | `real` | `1` | `simulate` 加载模型时的初始实时倍率；必须大于 0，1 为实时，小于 1 为慢放，不改变物理步长。 |
| [`offwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7955) | `int` | `640` | 离屏 OpenGL 缓冲区宽度，单位像素；运行时也可调整。 |
| [`offheight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7962) | `int` | `480` | 离屏 OpenGL 缓冲区高度，单位像素。 |
| [`ellipsoidinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7967) | `[false, true]` | `false` | 等效惯量显示形状：false 为盒，true 为椭球，不修改物理惯量。 |
| [`bvactive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7973) | `[false, true]` | `true` | 是否让碰撞和射线检测记录被相交的 BVH 节点供显示；关闭可减少高分辨率 mesh 模型的开销。 |

### `mujoco/visual/quality`：渲染质量

以下细分只改变显示用网格，不改变碰撞检测的解析表面。提高质量可能增加 GPU 开销。

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`shadowsize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7990) | `int` | `4096` | 阴影贴图的正方形边长；提高值可改善阴影，同时需配合灯光阴影覆盖范围。 |
| [`offsamples`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7998) | `int` | `4` | 离屏多重采样数，0 为关闭；不控制窗口上下文的抗锯齿。分割图原则上自动禁用，但后端若未遵守，可显式设为 0 避免标签混合。 |
| [`numslices`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8009) | `int` | `28` | 基本形状渲染网格绕 Z 轴的细分数，类似经线。 |
| [`numstacks`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8017) | `int` | `16` | 基本形状渲染网格沿 Z 轴的细分数，类似纬线。 |
| [`numquads`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8023) | `int` | `4` | box 面、自动生成平面及 height field 侧面的矩形细分数；增加细分有助于逐顶点光照。 |

### `mujoco/visual/headlight`：相机头灯

头灯随当前相机照射，不投射阴影；其光照与模型显式灯光相加。

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`ambient`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8043) | `real(3)` | `0.1 0.1 0.1` | 头灯的 OpenGL 环境光 RGB；alpha 固定为 1。 |
| [`diffuse`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8049) | `real(3)` | `0.4 0.4 0.4` | 头灯的 OpenGL 漫反射 RGB；alpha 固定为 1。 |
| [`specular`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8054) | `real(3)` | `0.5 0.5 0.5` | 头灯的 OpenGL 镜面反射 RGB；alpha 固定为 1。 |
| [`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8059) | `int` | `1` | 0 关闭头灯，任意非零值开启；这是整数开关。 |

### `mujoco/visual/map`：显示与扰动映射

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8074) | `real` | `100` | 鼠标平移扰动的刚度；内部使用单位质量、临界阻尼的弹簧阻尼模型，越大则同一目标偏差下的力越大。 |
| [`stiffnessrot`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8081) | `real` | `500` | 鼠标转动扰动的刚度，作用与上一项相似但用于旋转。 |
| [`force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8087) | `real` | `0.005` | 接触力和扰动力箭头的长度系数；显示长度为力大小乘该值，再除以模型平均 body 质量。 |
| [`torque`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8094) | `real` | `0.1` | 接触力矩和扰动力矩的显示长度系数；3.3.6 源文标记此显示功能当前禁用。 |
| [`alpha`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8100) | `real` | `0.3` | 开启透明显示时，将移动 body 上各 geom 的 alpha 乘以该值。 |
| [`fogstart`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8106) | `real` | `3` | 线性雾起始距离为 `stat.extent` 乘该值。 |
| [`fogend`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8112) | `real` | `10` | 线性雾终止距离为 `stat.extent` 乘该值。 |
| [`znear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8117) | `real` | `0.01` | 近裁剪距离为 `stat.extent` 乘该值，必须大于 0；过近损失深度精度，过远会裁掉近处目标。 |
| [`zfar`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8125) | `real` | `50` | 远裁剪距离为 `stat.extent` 乘该值。 |
| [`haze`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8130) | `real` | `0.3` | 启用 haze 且存在 skybox 时，地平线薄雾覆盖距离所占比例。 |
| [`shadowclip`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8136) | `real` | `1` | 定向灯阴影区域的半边长系数；以正负 `stat.extent` 乘该值限定垂直于灯方向的方形，越界阴影消失。 |
| [`shadowscale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8145) | `real` | `0.6` | 聚光灯阴影锥角为灯光 cutoff 乘该值；灯光 cutoff 内部上限为 80 度。 |
| [`actuatortendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8153) | `real` | `2` | 渲染肌腱执行器时，执行器宽度与肌腱宽度之比。 |

### `mujoco/visual/scale`：装饰对象尺度

以下均为 `real`，实际显示长度为属性值乘 `stat.meansize`；半径与长度不可互换。

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`forcewidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8168) | `real` | `0.1` | 接触力与扰动力箭头的半径。 |
| [`contactwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8173) | `real` | `0.3` | 接触点圆柱的半径，圆柱轴沿法线；短而宽时呈现切平面圆饼。 |
| [`contactheight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8179) | `real` | `0.1` | 接触点圆柱的高度。 |
| [`connect`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8184) | `real` | `0.2` | 自动连接 body 和关节形成骨架的 capsule 半径。 |
| [`com`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8189) | `real` | `0.4` | 运动学子树质心球的半径。 |
| [`camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8194) | `real` | `0.3` | 模型相机装饰对象的尺寸。 |
| [`light`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8199) | `real` | `0.3` | 模型灯光装饰对象的尺寸。 |
| [`selectpoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8204) | `real` | `0.2` | 鼠标选中点球的半径；对应显示标志可在视图中打印其局部或世界坐标。 |
| [`jointlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8211) | `real` | `1.0` | 关节轴箭头长度。 |
| [`jointwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8216) | `real` | `0.1` | 关节轴箭头半径。 |
| [`actuatorlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8221) | `real` | `0.7` | 作用于标量关节的执行器箭头长度。 |
| [`actuatorwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8226) | `real` | `0.2` | 作用于标量关节的执行器箭头半径。 |
| [`framelength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8231) | `real` | `1.0` | 坐标框架轴圆柱长度；世界坐标框架还会相对此值自动缩放。 |
| [`framewidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8237) | `real` | `0.1` | 坐标框架轴圆柱半径。 |
| [`constraint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8242) | `real` | `0.1` | 显示空间约束违反量的 capsule 半径。 |
| [`slidercrank`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8247) | `real` | `0.2` | slider-crank 机构 capsule 半径，机构第二部分相对此值自动缩放。 |
| [`frustum`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8253) | `real` | `10` | 显示相机视锥时，远平面到相机针孔的距离。 |

### `mujoco/visual/rgba`：装饰对象颜色

以下均为 `real(4)`，依次为 RGBA，分量应在 `[0,1]`；alpha 为 0 隐藏对应对象。这些是显示颜色，不改变接触或力学属性。

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`fog`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8268) | `real(4)` | `0 0 0 1` | 雾色；像素在 map 指定的距离范围逐渐趋向此色。 |
| [`haze`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8274) | `real(4)` | `1 1 1 1` | 地平线薄雾色，用于无限平面与 skybox 过渡，宜与两者地平线附近色域协调。 |
| [`force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8281) | `real(4)` | `1 0.5 0.5 1` | 扰动力箭头颜色。 |
| [`inertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8286) | `real(4)` | `0.8 0.2 0.2 0.6` | 等效惯量对象颜色；默认半透明便于观察内部 geom。 |
| [`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8292) | `real(4)` | `0.2 0.6 0.8 1` | 关节轴箭头颜色。 |
| [`actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8297) | `real(4)` | `0.2 0.25 0.2 1` | 控制量中性时的执行器颜色。 |
| [`actuatornegative`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8302) | `real(4)` | `0.2 0.6 0.9 1` | 控制量最负时的执行器颜色。 |
| [`actuatorpositive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8307) | `real(4)` | `0.9 0.4 0.2 1` | 控制量最正时的执行器颜色。 |
| [`com`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8312) | `real(4)` | `0.9 0.9 0.9 1` | 运动学子树质心球颜色。 |
| [`camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8317) | `real(4)` | `0.6 0.9 0.6 1` | 相机装饰对象颜色。 |
| [`light`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8322) | `real(4)` | `0.6 0.6 0.9 1` | 灯光装饰对象颜色。 |
| [`selectpoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8327) | `real(4)` | `0.9 0.9 0.1 1` | 选择点球颜色。 |
| [`connect`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8332) | `real(4)` | `0.2 0.2 0.8 1` | body 与关节骨架 capsule 的颜色。 |
| [`contactpoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8337) | `real(4)` | `0.9 0.6 0.2 1` | 接触点圆柱颜色。 |
| [`contactforce`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8342) | `real(4)` | `0.7 0.9 0.9 1` | 接触力箭头颜色；拆分法向/切向显示时用于法向分量。 |
| [`contactfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8348) | `real(4)` | `0.9 0.8 0.4 1` | 拆分显示时的接触切向力箭头颜色。 |
| [`contacttorque`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8353) | `real(4)` | `0.9 0.7 0.9 1` | 接触力矩箭头颜色；3.3.6 源文标记此功能当前禁用。 |
| [`contactgap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8358) | `real(4)` | `0.5 0.8 0.9 1` | 落在 contact gap、因而未进入接触力计算的接触颜色。 |
| [`rangefinder`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8363) | `real(4)` | `1 1 0.1 1` | rangefinder 射线线段颜色。 |
| [`constraint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8368) | `real(4)` | `0.9 0 0 1` | 空间约束违反量 capsule 的颜色。 |
| [`slidercrank`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8373) | `real(4)` | `0.5 0.3 0.8 1` | slider-crank 机构颜色。 |
| [`crankbroken`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8378) | `real(4)` | `0.9 0 0 1` | 指定连杆长度无法维持、机构处于“断开”构型时的曲柄颜色。 |
| [`frustum`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8384) | `real(4)` | `1 1 0 0.2` | 相机视锥颜色。 |
| [`bv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8389) | `real(4)` | `0 1 0 0.5` | 包围体颜色。 |
| [`bvactive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8394) | `real(4)` | `1 0 0 0.5` | 被标为活动的包围体颜色，仅在 global/bvactive 启用时有对应标记。 |

### `mujoco/statistic`：模型统计覆盖

这些字段均可选，省略时保留编译器计算结果；覆盖的是统计/缩放量，不会统一重标定模型的质量或几何。

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`meanmass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1060) | `real` | `可选` | 覆盖编译器计算的平均 body 质量，不计无质量的 world；运行时用于缩放扰动力。 |
| [`meaninertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1067) | `real` | `可选` | 覆盖初始 `qpos0` 下广义惯量矩阵对角元的平均值；用于缩放求解器提前终止所用的代价和梯度。 |
| [`meansize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1074) | `real` | `可选` | 覆盖平均 body 半径的启发式值，作为 visual/scale 的长度单位；只影响该显示尺度，无其他副作用。 |
| [`extent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1085) | `real` | `可选` | 覆盖初始模型包围盒边长的一半，必须严格为正；用于 map 中部分距离缩放，初始自由相机距 center 为其 1.5 倍。 |
| [`center`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1094) | `real(3)` | `可选` | 覆盖初始整体包围盒中心，作为自由相机初始观察目标。 |

## `<extension>`：插件声明

`extension` 是无属性分组；当前扩展类型为引擎插件。配置字符串与显式实例的生命周期见 [插件指南](07_PLUGINS.md)。

### `mujoco/extension/plugin`：所需插件

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9193) | `string` | `必填，无默认值` | 模型仿真依赖的已注册引擎插件标识符；不是动态库文件路径，也不会代替插件加载。 |

### `mujoco/extension/plugin/instance`：显式插件实例

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9207) | `string` | `必填，无默认值` | 插件实例名；多个模型元素共享插件实例或需要全局配置时，应显式声明实例。 |

### `mujoco/extension/plugin/instance/config`：实例配置

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9225) | `string` | `可选` | 插件配置键；合法键与校验规则由具体插件声明。 |
| [`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9232) | `string` | `可选` | 该键对应的配置字符串；解析含义由插件决定。 |

## `<custom>`：自定义模型数据

`custom` 是无属性分组。这里的数据保存在 `MjModel`，不要与 `MjData.userdata` 混淆。

### `mujoco/custom/numeric`：自定义数值数组

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9097) | `string` | `必填，无默认值` | 必填数组名称，供运行时查找。 |
| [`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9103) | `int` | `可选` | 以 double 元素数指定容量；省略时从 data 长度推断。 |
| [`data`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9109) | `real(size)` | `0 0 ...` | 复制到 mjModel 的数值；指定 size 后不得超长，不足部分补零；省略 size 时必须提供 data。 |

### `mujoco/custom/text`：自定义文本

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9126) | `string` | `必填，无默认值` | 必填文本字段名。 |
| [`data`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9131) | `string` | `必填，无默认值` | 复制到 mjModel 的文本，可供用户回调或自定义计算读取。 |

### `mujoco/custom/tuple`：对象元组

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9145) | `string` | `必填，无默认值` | 必填元组名；元组是对模型对象的引用列表，不是数值数组。 |

### `mujoco/custom/tuple/element`：元组成员

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9159) | `(any element type that can be named)` | `必填，无默认值` | 成员对象类型，可为任何支持命名的 MuJoCo 元素类型。 |
| [`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9164) | `string` | `必填，无默认值` | 对应类型下的已有对象名；也可引用 tuple，包括自引用。 |
| [`prm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9170) | `real` | `0` | 与此成员关联的实数参数，其语义由用户决定。 |

## `<keyframe>`：关键帧

`keyframe` 本身无属性。关键帧按出现顺序存放，可用于保存与恢复关心的状态；引擎动力学并不要求存在关键帧。分配数量取 `<size nkey>` 与实际 `<key>` 数的较大者。未定义的剩余关键帧为零，qpos 则用 qpos0。已有 key 中未完整指定的向量分量按默认构型补齐；恢复可用 `mj_resetDataKeyframe`。关键帧不是包含 warmstart、外力和回调状态的完整可复现检查点。

### `mujoco/keyframe/key`：关键帧状态

| 属性 | 类型或可选值 | 默认值/要求 | 中文释义 |
| --- | --- | --- | --- |
| [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7825) | `string` | `可选` | 关键帧名称，可省略。 |
| [`time`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7830) | `real` | `0` | 设定该关键帧时复制到 `MjData.time` 的仿真时间。 |
| [`qpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7835) | `real(mjModel.nq)` | `取 mjModel.qpos0` | 复制到 `qpos` 的广义位置；默认采用 `qpos0`，不是全零四元数。 |
| [`qvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7840) | `real(mjModel.nv)` | `0 0 ...` | 复制到 `qvel` 的广义速度；长度是 nv，3.3.6 源文此处的 nq 是排版错误，位置与速度维度不可混用。 |
| [`act`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7845) | `real(mjModel.na)` | `0 0 ...` | 复制到 `act` 的有状态执行器激活向量。 |
| [`ctrl`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7850) | `real(mjModel.nu)` | `0 0 ...` | 复制到 `ctrl` 的执行器控制向量。 |
| [`mpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7855) | `real(3*mjModel.nmocap)` | `取 mjModel.body_pos` | 按 mocap body 次序拼接的位置，默认取相应 body 的初始 body_pos，不包含所有 body 的位置。 |
| [`mquat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7860) | `real(4*mjModel.nmocap)` | `取 mjModel.body_quat` | 按 mocap body 次序拼接的四元数，默认取相应 body 的初始 body_quat。 |


关键帧维度勘误已在现有 WSL MuJoCo 3.3.6 实测：含 free joint 的模型得到 `nq=7`、`nv=6`，六分量 `qvel` 成功编译，`key_qvel.shape == (1, 6)`。官方原文 `qvel: real(mjModel.nq)` 应按速度数组契约读作 `real(mjModel.nv)`。`contactgap` 默认颜色在源文用逗号排版，表中按合法 XML 数组写为空白分隔。

## schema 表外的元元素

下列字段独立于附录计数。元元素负责合并或变换源模型。编译后的模型保留这些操作的结果。 [官方元元素参考](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#meta-element)

| 元素 | 属性 | 类型与释义 |
| --- | --- | --- |
| `include` | `file` | string，必填。相对于主 MJCF 文件所在目录的 XML 路径。被包含文件外层元素会移除，其子元素插入当前位置。同一文件在一次组装中至多包含一次。 |
| `frame` | `name` | string，可选。编译前的帧名称。 |
| `frame` | `childclass` | string，可选。为后代元素选默认类，直到被局部 `class` 或更近的 `childclass` 覆盖。 |
| `frame` | `pos` | real(3)，默认 `0 0 0`。相对于父帧的平移。 |
| `frame` | `quat`、`axisangle`、`xyaxes`、`zaxis`、`euler` | 任选一种[共用朝向属性](#共用朝向属性)。编译将该帧的变换累计到直接子元素。 |
| `replicate` | `count` | int，必填，须为正。复制帧及其元素，名称按从零开始的索引添加补零后缀。 |
| `replicate` | `sep` | string，可选。在名称与数字后缀之间加分隔串。嵌套时先添加内层后缀。 |
| `replicate` | `offset` | real(3)，可选。相邻副本间的平移，以前一副本帧表达，第一个副本使用父帧。 |
| `replicate` | `euler` | real(3)，可选。相邻副本的欧拉角增量，按 `compiler/angle` 和 `compiler/eulerseq` 解释并逐次累计。 |

## 附录 · MJCF schema 标签路径与属性名

本表索引 MuJoCo 3.3.6 的标签结构、元素出现次数和属性名称。路径、标签和属性均保留原始拼写。标签与属性名链接到该版本官方参考原文的对应行，可继续查阅类型、默认值、必填条件及使用语义。索引覆盖 **169 条 schema 路径、1,448 条路径与属性名组合**，涉及 **395 个不同的属性名**。表中标注了其中两个会被该版本 schema 校验拒绝的条目。

出现次数以同一个父元素为单位。`!` 表示必须且只能出现一次，`?` 表示可省略且最多一次，`*` 表示可省略并允许多次，`R` 表示可省略、可多次出现并允许同名递归。属性栏中的「—」表示该元素没有 schema 属性。

- 路径按源码的 schema 命名书写。`mujoco/body` 是递归的 `body` 模板，根级容器在实际 MJCF 中写作 `<worldbody>`，嵌套刚体写作 `<body>`。根级 `<worldbody>` 由原生读取器要求不带属性。这里的 `body` 属性供嵌套刚体查阅。 [元素匹配源码](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_util.cc#L339-L350) · [根级属性检查](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L3410-L3426)
- `include`、`frame` 和 `replicate` 属于 schema 表外的元元素，见官方说明。递归路径只列模板一次，避免重复展开。 [元元素](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L106)
- `mujoco/sensor/contact` 的源码初始化器和文档均列出 14 个名称，源码声明的计数是 12。3.3.6 构造校验规则时只读取前 12 个名称，末尾的 `noise` 和 `user` 因此会被 schema 校验拒绝，表中加 † 标出。按读取器实际装入的属性名计，共 **1,446 条路径与属性名组合**。 [该项 schema 源码](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L488-L489) · [schema 构造](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_util.cc#L189-L198) · [属性校验](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_util.cc#L372-L378)

来源 [官方 3.3.6 XML Reference](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html) · [官方 schema 表](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLschema.rst) · [原生读取器 schema](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/xml/xml_native_reader.cc#L100-L508)

### 根元素 `mujoco`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L273) | `!` | [`model`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L280) |

### 编译 `compiler`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/compiler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L668) | `*` | [`autolimits`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L676)、[`boundmass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L685)、[`boundinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L693)、[`settotalmass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L699)、[`balanceinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L708)、[`strippath`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L716)、[`coordinate`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L722)、[`angle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L730)、[`fitaabb`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L741)、[`eulerseq`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L752)、[`meshdir`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L761)、[`texturedir`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L771)、[`discardvisual`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L783)、[`usethread`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L802)、[`fusestatic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L808)、[`inertiafromgeom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L821)、[`inertiagrouprange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L843)、[`saveinertial`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L854)、[`assetdir`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L777)、[`alignfree`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L835) |
| [`mujoco/compiler/lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L859) | `?` | [`mode`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L868)、[`useexisting`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L876)、[`uselimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L885)、[`accel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L894)、[`maxforce`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L901)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L910)、[`timestep`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L918)、[`inttotal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L926)、[`interval`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L932)、[`tolrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L944) |

### 仿真选项 `option`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/option`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L287) | `*` | [`timestep`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L297)、[`apirate`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L311)、[`impratio`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L318)、[`tolerance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L420)、[`ls_tolerance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L434)、[`noslip_tolerance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L446)、[`ccd_tolerance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L457)、[`gravity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L328)、[`wind`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L335)、[`magnetic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L344)、[`density`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L350)、[`viscosity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L358)、[`o_margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L369)、[`o_solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L377)、[`o_solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L378)、[`o_friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L379)、[`integrator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L385)、[`cone`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L393)、[`jacobian`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L399)、[`solver`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L405)、[`iterations`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L412)、[`ls_iterations`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L427)、[`noslip_iterations`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L439)、[`ccd_iterations`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L451)、[`sdf_iterations`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L462)、[`sdf_initpoints`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L467)、[`actuatorgroupdisable`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L476) |
| [`mujoco/option/flag`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L486) | `?` | [`constraint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L499)、[`equality`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L506)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L511)、[`limit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L516)、[`contact`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L521)、[`spring`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L526)、[`damper`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L534)、[`gravity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L542)、[`clampctrl`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L548)、[`warmstart`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L554)、[`filterparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L562)、[`actuation`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L568)、[`refsafe`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L574)、[`sensor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L582)、[`midphase`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L588)、[`eulerdamp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L608)、[`autoreset`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L614)、[`nativeccd`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L594)、[`island`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L600)、[`override`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L619)、[`energy`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L624)、[`fwdinv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L639)、[`invdiscrete`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L647)、[`multiccd`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L659) |

### 内存与容量 `size`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L953) | `*` | [`memory`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L962)、[`njmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L971)、[`nconmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L978)、[`nstack`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L986)、[`nuserdata`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L994)、[`nkey`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1000)、[`nuser_body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1007)、[`nuser_jnt`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1014)、[`nuser_geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1019)、[`nuser_site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1024)、[`nuser_cam`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1029)、[`nuser_tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1034)、[`nuser_actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1039)、[`nuser_sensor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1044) |

### 可视化 `visual`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/visual`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7867) | `*` | — |
| [`mujoco/visual/global`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7883) | `?` | [`cameraid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7891)、[`orthographic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7897)、[`fovy`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7903)、[`ipd`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7914)、[`azimuth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7920)、[`elevation`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7929)、[`linewidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7938)、[`glow`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7943)、[`offwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7955)、[`offheight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7962)、[`realtime`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7949)、[`ellipsoidinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7967)、[`bvactive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7973) |
| [`mujoco/visual/quality`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7980) | `?` | [`shadowsize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7990)、[`offsamples`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7998)、[`numslices`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8009)、[`numstacks`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8017)、[`numquads`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8023) |
| [`mujoco/visual/headlight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8032) | `?` | [`ambient`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8043)、[`diffuse`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8049)、[`specular`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8054)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8059) |
| [`mujoco/visual/map`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8065) | `?` | [`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8074)、[`stiffnessrot`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8081)、[`force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8087)、[`torque`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8094)、[`alpha`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8100)、[`fogstart`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8106)、[`fogend`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8112)、[`znear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8117)、[`zfar`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8125)、[`haze`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8130)、[`shadowclip`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8136)、[`shadowscale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8145)、[`actuatortendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8153) |
| [`mujoco/visual/scale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8159) | `?` | [`forcewidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8168)、[`contactwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8173)、[`contactheight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8179)、[`connect`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8184)、[`com`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8189)、[`camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8194)、[`light`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8199)、[`selectpoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8204)、[`jointlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8211)、[`jointwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8216)、[`actuatorlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8221)、[`actuatorwidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8226)、[`framelength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8231)、[`framewidth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8237)、[`constraint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8242)、[`slidercrank`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8247)、[`frustum`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8253) |
| [`mujoco/visual/rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8259) | `?` | [`fog`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8268)、[`haze`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8274)、[`force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8281)、[`inertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8286)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8292)、[`actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8297)、[`actuatornegative`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8302)、[`actuatorpositive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8307)、[`com`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8312)、[`camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8317)、[`light`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8322)、[`selectpoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8327)、[`connect`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8332)、[`contactpoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8337)、[`contactforce`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8342)、[`contactfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8348)、[`contacttorque`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8353)、[`contactgap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8358)、[`rangefinder`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8363)、[`constraint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8368)、[`slidercrank`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8373)、[`crankbroken`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8378)、[`frustum`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8384)、[`bv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8389)、[`bvactive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8394) |

### 模型统计 `statistic`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/statistic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1050) | `*` | [`meaninertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1067)、[`meanmass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1060)、[`meansize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1074)、[`extent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1085)、[`center`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1094) |

### 默认类 `default`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/default`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8401) | `R` | [`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8410) |
| [`mujoco/default/mesh`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8417) | `?` | [`scale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8419)、[`maxhullvert`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8421)、[`inertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8423) |
| [`mujoco/default/material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8432) | `?` | [`texture`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8434)、[`emission`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8436)、[`specular`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8438)、[`shininess`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8440)、[`reflectance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8442)、[`metallic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8444)、[`roughness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8446)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8448)、[`texrepeat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8450)、[`texuniform`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8452) |
| [`mujoco/default/joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8461) | `?` | [`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8463)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8465)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8467)、[`axis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8469)、[`springdamper`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8471)、[`limited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8473)、[`actuatorfrclimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8475)、[`solreflimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8479)、[`solimplimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8481)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8483)、[`solimpfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8485)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8487)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8489)、[`actuatorfrcrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8491)、[`actuatorgravcomp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8477)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8493)、[`ref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8495)、[`springref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8497)、[`armature`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8499)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8501)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8503)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8505) |
| [`mujoco/default/geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8514) | `?` | [`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8516)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8518)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8520)、[`contype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8522)、[`conaffinity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8524)、[`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8526)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8528)、[`priority`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8530)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8532)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8534)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8536)、[`mass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8538)、[`density`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8540)、[`shellinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8542)、[`solmix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8544)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8546)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8548)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8550)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8552)、[`fromto`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8554)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8556)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8558)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8560)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8562)、[`hfield`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8564)、[`mesh`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8566)、[`fitscale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8568)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8570)、[`fluidshape`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8572)、[`fluidcoef`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8574)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8576) |
| [`mujoco/default/site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8585) | `?` | [`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8587)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8589)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8591)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8593)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8595)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8597)、[`fromto`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8599)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8601)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8603)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8605)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8607)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8609)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8611) |
| [`mujoco/default/camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8653) | `?` | [`orthographic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8619)、[`fovy`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8621)、[`ipd`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8625)、[`resolution`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8623)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8627)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8629)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8631)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8633)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8635)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8637)、[`mode`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8639)、[`focal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8643)、[`focalpixel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8645)、[`principal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8647)、[`principalpixel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8649)、[`sensorsize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8651)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8641) |
| [`mujoco/default/light`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8663) | `?` | [`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8665)、[`dir`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8667)、[`bulbradius`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8685)、[`intensity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8679)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8687)、[`directional`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8671)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8669)、[`castshadow`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8673)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8675)、[`attenuation`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8689)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8691)、[`exponent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8693)、[`ambient`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8681)、[`diffuse`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8677)、[`specular`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8683)、[`mode`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8695) |
| [`mujoco/default/pair`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8704) | `?` | [`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8706)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8708)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8710)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8712)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8714)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8716)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8718) |
| [`mujoco/default/equality`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8727) | `?` | [`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8729)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8731)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8733) |
| [`mujoco/default/tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8744) | `?` | [`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8746)、[`limited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8748)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8752)、[`solreflimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8756)、[`solimplimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8758)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8760)、[`solimpfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8762)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8764)、[`springlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8766)、[`width`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8768)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8770)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8772)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8774)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8776)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8778)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8780) |
| [`mujoco/default/general`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8790) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8792)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8794)、[`actlimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8796)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8798)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8800)、[`actrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8802)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8804)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8806)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8808)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8810)、[`actdim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8812)、[`dyntype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8814)、[`gaintype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8816)、[`biastype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8818)、[`dynprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8820)、[`gainprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8822)、[`biasprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8824)、[`actearly`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8826) |
| [`mujoco/default/motor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8836) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8838)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8840)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8842)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8844)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8846)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8848)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8850)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8852) |
| [`mujoco/default/position`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8864) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8866)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8868)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8870)、[`inheritrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8872)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8874)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8876)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8878)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8880)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8882)、[`kp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8884)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8886)、[`dampratio`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8888)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8890) |
| [`mujoco/default/velocity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8899) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8901)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8903)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8905)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8907)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8909)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8911)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8913)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8915)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8917) |
| [`mujoco/default/intvelocity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8926) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8928)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8930)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8932)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8934)、[`actrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8936)、[`inheritrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8938)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8940)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8942)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8944)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8946)、[`kp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8948)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8950)、[`dampratio`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8952) |
| [`mujoco/default/damper`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8961) | `?` | [`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8963)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8965)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8967)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8969)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8971)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8973)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8975)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8977) |
| [`mujoco/default/cylinder`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8986) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8988)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8990)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8992)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8994)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8996)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L8998)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9000)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9002)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9004)、[`area`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9006)、[`diameter`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9008)、[`bias`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9010) |
| [`mujoco/default/muscle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9019) | `?` | [`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9021)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9023)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9025)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9027)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9029)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9031)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9033)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9035)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9037)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9039)、[`force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9041)、[`scale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9043)、[`lmin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9045)、[`lmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9047)、[`vmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9049)、[`fpmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9051)、[`fvmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9053) |
| [`mujoco/default/adhesion`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9062) | `?` | [`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9064)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9066)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9068)、[`gain`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9070)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9072)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9074) |

### 扩展 `extension`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/extension`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9176) | `*` | — |
| [`mujoco/extension/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9185) | `*` | [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9193) |
| [`mujoco/extension/plugin/instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9198) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9207) |
| [`mujoco/extension/plugin/instance/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9214) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9225)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9232) |

### 自定义数据 `custom`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/custom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9082) | `*` | — |
| [`mujoco/custom/numeric`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9090) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9097)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9103)、[`data`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9109) |
| [`mujoco/custom/text`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9118) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9126)、[`data`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9131) |
| [`mujoco/custom/tuple`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9137) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9145) |
| [`mujoco/custom/tuple/element`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9151) | `*` | [`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9159)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9164)、[`prm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9170) |

### 资产 `asset`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/asset`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1103) | `*` | — |
| [`mujoco/asset/mesh`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1116) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1235)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1241)、[`content_type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1246)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1254)、[`vertex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1300)、[`normal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1306)、[`texcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1312)、[`face`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1318)、[`refpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1324)、[`refquat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1330)、[`scale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1261)、[`smoothnormal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1285)、[`maxhullvert`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1293)、[`inertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1267)、[`builtin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1336)、[`params`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1431)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1437) |
| [`mujoco/asset/mesh/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1442) | `*` | [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1449)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1454) |
| [`mujoco/asset/mesh/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |
| [`mujoco/asset/hfield`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1461) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1502)、[`content_type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1508)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1516)、[`nrow`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1525)、[`ncol`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1533)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1545)、[`elevation`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1538) |
| [`mujoco/asset/skin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1567) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1572)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1573)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1578)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1579)、[`inflate`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1577)、[`vertex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1574)、[`texcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1575)、[`face`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1576)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1580) |
| [`mujoco/asset/skin/bone`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4428) | `*` | [`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4436)、[`bindpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4441)、[`bindquat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4446)、[`vertid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4451)、[`vertweight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4459) |
| [`mujoco/asset/texture`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1587) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1611)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1619)、[`colorspace`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1656)、[`content_type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1662)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1670)、[`gridsize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1676)、[`gridlayout`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1687)、[`fileright`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1706)、[`fileleft`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1708)、[`fileup`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1710)、[`filedown`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1712)、[`filefront`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1714)、[`fileback`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1716)、[`builtin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1732)、[`rgb1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1754)、[`rgb2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1760)、[`mark`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1765)、[`markrgb`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1773)、[`random`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1778)、[`width`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1786)、[`height`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1793)、[`hflip`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1800)、[`vflip`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1805)、[`nchannel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1810) |
| [`mujoco/asset/material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1817) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1829)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1834)、[`texture`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1839)、[`texrepeat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1852)、[`texuniform`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1858)、[`emission`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1869)、[`specular`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1876)、[`shininess`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1883)、[`reflectance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1891)、[`metallic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1901)、[`roughness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1909)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1917) |
| [`mujoco/asset/material/layer`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1926) | `*` | [`texture`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1935)、[`role`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1940) |
| [`mujoco/asset/model`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1980) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1986)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1992)、[`content_type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L1997) |

### 运动学树 `body`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2003) | `R` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2014)、[`childclass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2019)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2037)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2042)、[`mocap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2026)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2044)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2046)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2048)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2050)、[`gravcomp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2055)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2063) |
| [`mujoco/body/inertial`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2069) | `?` | [`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2081)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2087)、[`mass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2100)、[`diaginertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2109)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2089)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2091)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2093)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2095)、[`fullinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2115) |
| [`mujoco/body/joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2124) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2138)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2143)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2148)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2174)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2180)、[`axis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2186)、[`springdamper`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2193)、[`limited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2233)、[`actuatorfrclimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2249)、[`solreflimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2202)、[`solimplimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2204)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2209)、[`solimpfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2211)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2216)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2222)、[`actuatorfrcrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2241)、[`actuatorgravcomp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2259)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2269)、[`ref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2276)、[`springref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2286)、[`armature`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2306)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2321)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2329)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2336) |
| [`mujoco/body/freejoint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2342) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2360)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2365)、[`align`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2371) |
| [`mujoco/body/geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2386) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2405)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2410)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2415)、[`contype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2485)、[`conaffinity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2493)、[`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2498)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2520)、[`priority`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2529)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2535)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2568)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2588)、[`mass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2598)、[`density`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2607)、[`shellinertia`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2615)、[`solmix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2623)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2629)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2631)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2636)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2645)、[`fromto`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2652)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2671)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2676)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2678)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2680)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2682)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2684)、[`hfield`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2689)、[`mesh`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2695)、[`fitscale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2707)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2581)、[`fluidshape`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2714)、[`fluidcoef`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2721)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2760) |
| [`mujoco/body/geom/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2765) | `*` | [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2772)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2777) |
| [`mujoco/body/geom/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |
| [`mujoco/body/attach`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3862) | `*` | [`model`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3888)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3893)、[`prefix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3899) |
| [`mujoco/body/site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2783) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2796)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2801)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2806)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2812)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2845)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2850)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2818)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2829)、[`fromto`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2834)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2852)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2854)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2856)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2858)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2823)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2863) |
| [`mujoco/body/camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2869) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2884)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2889)、[`orthographic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2919)、[`fovy`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2925)、[`ipd`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2971)、[`resolution`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2934)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2978)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2983)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2985)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2987)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2989)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2991)、[`mode`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2894)、[`target`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2913)、[`focal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2941)、[`focalpixel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2947)、[`principal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2953)、[`principalpixel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2959)、[`sensorsize`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2965)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L2998) |
| [`mujoco/body/light`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3004) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3021)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3026)、[`directional`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3050)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3044)、[`castshadow`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3056)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3074)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3079)、[`dir`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3085)、[`bulbradius`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3123)、[`intensity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3101)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3117)、[`attenuation`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3129)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3135)、[`exponent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3140)、[`ambient`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3107)、[`diffuse`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3090)、[`specular`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3112)、[`mode`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3031)、[`target`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3038)、[`texture`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3096) |
| [`mujoco/body/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3844) | `*` | [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3851)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3856) |
| [`mujoco/body/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |
| [`mujoco/body/composite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3145) | `*` | [`prefix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3160)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3167)、[`count`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3179)、[`offset`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3189)、[`vertex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3200)、[`initial`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3205)、[`curve`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3210)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3216)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3195) |
| [`mujoco/body/composite/joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3223) | `*` | [`kind`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3232)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3257)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3259)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3261)、[`armature`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3263)、[`solreffix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3244)、[`solimpfix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3246)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3281)、[`axis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3255)、[`limited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3265)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3267)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3269)、[`solreflimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3271)、[`solimplimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3273)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3275)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3277)、[`solimpfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3279) |
| [`mujoco/body/composite/skin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3363) | `?` | [`texcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3374)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3383)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3387)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3385)、[`inflate`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3392)、[`subgrid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3403) |
| [`mujoco/body/composite/geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3291) | `?` | [`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3301)、[`contype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3303)、[`conaffinity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3305)、[`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3307)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3309)、[`priority`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3311)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3313)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3315)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3317)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3319)、[`mass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3321)、[`density`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3323)、[`solmix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3325)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3327)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3329)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3331)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3333) |
| [`mujoco/body/composite/site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3344) | `?` | [`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3351)、[`size`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3353)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3355)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3357) |
| [`mujoco/body/composite/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3413) | `*` | [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3420)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3425) |
| [`mujoco/body/composite/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |
| [`mujoco/body/flexcomp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3432) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3505)、[`type`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3557)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3705)、[`dim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3511)、[`dof`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3522)、[`count`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3616)、[`spacing`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3622)、[`radius`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3702)、[`rigid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3670)、[`mass`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3649)、[`inertiabox`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3655)、[`scale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3696)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3662)、[`point`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3628)、[`element`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3634)、[`texcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3640)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3703)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3704)、[`flatskin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3706)、[`pos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3677)、[`quat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3682)、[`axisangle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3688)、[`xyaxes`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3689)、[`zaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3690)、[`euler`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3691)、[`origin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3712) |
| [`mujoco/body/flexcomp/edge`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3747) | `?` | [`equality`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3756)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3762)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3763)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3768)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3769) |
| [`mujoco/body/flexcomp/elasticity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3775) | `?` | [`young`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3780)、[`poisson`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3781)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3782)、[`thickness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3783)、[`elastic2d`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3784) |
| [`mujoco/body/flexcomp/contact`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3719) | `?` | [`contype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3728)、[`conaffinity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3729)、[`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3730)、[`priority`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3731)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3732)、[`solmix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3733)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3734)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3735)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3736)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3737)、[`internal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3724)、[`selfcollide`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3725)、[`activelayers`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3727)、[`vertcollide`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3726)、[`passive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3738) |
| [`mujoco/body/flexcomp/pin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3793) | `*` | [`id`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3803)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3810)、[`grid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3815)、[`gridrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3820) |
| [`mujoco/body/flexcomp/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3826) | `*` | [`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3833)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3838) |
| [`mujoco/body/flexcomp/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |

### 可变形对象 `deformable`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/deformable`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4061) | `*` | — |
| [`mujoco/deformable/flex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4069) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4082)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4155)、[`dim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4087)、[`radius`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4093)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4142)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4148)、[`flatskin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4135)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4099)、[`vertex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4107)、[`element`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4124)、[`texcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4113)、[`elemtexcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4119)、[`node`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4161) |
| [`mujoco/deformable/flex/contact`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4234) | `?` | [`contype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4284)、[`conaffinity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4285)、[`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4286)、[`priority`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4287)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4288)、[`solmix`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4289)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4290)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4291)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4292)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4293)、[`internal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4242)、[`selfcollide`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4256)、[`activelayers`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4273)、[`vertcollide`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4266)、[`passive`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4302) |
| [`mujoco/deformable/flex/edge`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4168) | `?` | [`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4180)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4185) |
| [`mujoco/deformable/flex/elasticity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4191) | `?` | [`young`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4202)、[`poisson`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4208)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4215)、[`thickness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4221)、[`elastic2d`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4228) |
| [`mujoco/deformable/skin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4310) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4372)、[`file`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4377)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4409)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4414)、[`inflate`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4403)、[`vertex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4384)、[`texcoord`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4389)、[`face`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4398)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4421) |
| [`mujoco/deformable/skin/bone`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4428) | `*` | [`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4436)、[`bindpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4441)、[`bindquat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4446)、[`vertid`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4451)、[`vertweight`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4459) |

### 碰撞配对 `contact`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/contact`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3946) | `*` | — |
| [`mujoco/contact/pair`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3956) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3966)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3971)、[`geom1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3976)、[`geom2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3981)、[`condim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3988)、[`friction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L3993)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4002)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4009)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4004)、[`gap`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4028)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4023) |
| [`mujoco/contact/exclude`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4036) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4045)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4050)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4055) |

### 等式约束 `equality`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/equality`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4468) | `*` | — |
| [`mujoco/equality/connect`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4478) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4494)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4499)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4518)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4524)、[`anchor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4530)、[`site1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4537)、[`site2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4547)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4504)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4511)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4513) |
| [`mujoco/equality/weld`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4553) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4572)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4574)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4585)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4591)、[`relpose`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4597)、[`anchor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4605)、[`site1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4612)、[`site2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4623)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4576)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4578)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4580)、[`torquescale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4629) |
| [`mujoco/equality/joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4640) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4649)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4651)、[`joint1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4662)、[`joint2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4667)、[`polycoef`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4672)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4653)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4655)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4657) |
| [`mujoco/equality/tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4685) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4693)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4695)、[`tendon1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4706)、[`tendon2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4711)、[`polycoef`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4716)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4697)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4699)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4701) |
| [`mujoco/equality/flex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4723) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4733)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4734)、[`flex`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4742)、[`active`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4735)、[`solref`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4736)、[`solimp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4737) |

### 肌腱 `tendon`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4757) | `*` | — |
| [`mujoco/tendon/spatial`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4768) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4801)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4806)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4811)、[`limited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4817)、[`actuatorfrclimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4824)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4833)、[`actuatorfrcrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4839)、[`solreflimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4846)、[`solimplimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4848)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4853)、[`solimpfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4855)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4869)、[`springlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4891)、[`width`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4874)、[`material`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4880)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4860)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4904)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4909)、[`armature`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4927)、[`rgba`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4885)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4941) |
| [`mujoco/tendon/spatial/site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4947) | `*` | [`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4955) |
| [`mujoco/tendon/spatial/geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4961) | `*` | [`geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4972)、[`sidesite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4978) |
| [`mujoco/tendon/spatial/pulley`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L4987) | `*` | [`divisor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5000) |
| [`mujoco/tendon/fixed`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5011) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5022)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5024)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5026)、[`limited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5028)、[`actuatorfrclimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5030)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5032)、[`actuatorfrcrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5034)、[`solreflimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5036)、[`solimplimit`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5038)、[`solreffriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5040)、[`solimpfriction`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5042)、[`frictionloss`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5044)、[`springlength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5048)、[`margin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5046)、[`stiffness`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5050)、[`damping`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5052)、[`armature`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5054)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5056) |
| [`mujoco/tendon/fixed/joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5067) | `*` | [`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5075)、[`coef`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5080) |

### 执行器 `actuator`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5086) | `*` | — |
| [`mujoco/actuator/general`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5097) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5106)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5111)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5116)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5122)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5131)、[`actlimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5138)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5147)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5154)、[`actrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5161)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5169)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5174)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5183)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5268)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5189)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5204)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5248)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5261)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5254)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5210)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5226)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5240)、[`actdim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5273)、[`dyntype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5281)、[`gaintype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5299)、[`biastype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5317)、[`dynprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5331)、[`gainprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5339)、[`biasprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5347)、[`actearly`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5354) |
| [`mujoco/actuator/motor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5360) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5384)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5386)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5388)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5390)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5392)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5394)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5396)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5398)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5400)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5402)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5418)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5404)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5406)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5408)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5412)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5410)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5414)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5416) |
| [`mujoco/actuator/position`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5430) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5449)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5451)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5453)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5455)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5457)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5459)、[`inheritrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5527)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5461)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5463)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5465)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5467)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5483)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5469)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5471)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5473)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5477)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5475)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5479)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5481)、[`kp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5493)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5498)、[`dampratio`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5504)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5520) |
| [`mujoco/actuator/velocity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5541) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5562)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5564)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5566)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5568)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5570)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5572)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5574)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5576)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5578)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5580)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5596)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5582)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5584)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5586)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5590)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5588)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5592)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5594)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5606) |
| [`mujoco/actuator/intvelocity`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5612) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5632)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5634)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5636)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5638)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5640)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5642)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5644)、[`actrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5646)、[`inheritrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5694)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5648)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5650)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5652)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5668)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5654)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5656)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5658)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5662)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5660)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5664)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5666)、[`kp`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5678)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5683)、[`dampratio`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5689) |
| [`mujoco/actuator/damper`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5700) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5722)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5724)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5726)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5730)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5732)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5734)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5736)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5738)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5740)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5756)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5742)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5744)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5746)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5750)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5748)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5752)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5754)、[`kv`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5765) |
| [`mujoco/actuator/cylinder`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5771) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5790)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5792)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5794)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5796)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5798)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5800)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5802)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5804)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5806)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5808)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5824)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5810)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5812)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5814)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5818)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5816)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5820)、[`refsite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5822)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5834)、[`area`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5839)、[`diameter`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5844)、[`bias`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5849) |
| [`mujoco/actuator/muscle`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5855) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5874)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5876)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5878)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5880)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5882)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5884)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5886)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5888)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5890)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5892)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5904)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5894)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5896)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5898)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5902)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5900)、[`timeconst`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5915)、[`tausmooth`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5920)、[`range`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5926)、[`force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5931)、[`scale`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5937)、[`lmin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5945)、[`lmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5950)、[`vmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5955)、[`fpmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5960)、[`fvmax`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5965) |
| [`mujoco/actuator/adhesion`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L5971) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6004)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6006)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6008)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6010)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6012)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6014)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6016)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6024)、[`gain`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6029) |
| [`mujoco/actuator/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6037) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6069)、[`class`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6071)、[`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6044)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6049)、[`group`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6073)、[`ctrllimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6077)、[`forcelimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6079)、[`actlimited`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6075)、[`ctrlrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6081)、[`forcerange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6083)、[`actrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6062)、[`lengthrange`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6085)、[`gear`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6087)、[`cranklength`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6089)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6091)、[`jointinparent`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6093)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6095)、[`actdim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6105)、[`dyntype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6054)、[`dynprm`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6107)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6097)、[`cranksite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6099)、[`slidersite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6101)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6103)、[`actearly`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6109) |
| [`mujoco/actuator/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |

### 传感器 `sensor`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/sensor`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6120) | `*` | — |
| [`mujoco/sensor/touch`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6136) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6148)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6159)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6152)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6150)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6154) |
| [`mujoco/sensor/accelerometer`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6165) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6176)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6187)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6180)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6178)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6182) |
| [`mujoco/sensor/velocimeter`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6193) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6201)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6212)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6205)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6203)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6207) |
| [`mujoco/sensor/gyro`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6218) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6228)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6239)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6232)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6230)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6234) |
| [`mujoco/sensor/force`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6245) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6258)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6269)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6262)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6260)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6264) |
| [`mujoco/sensor/torque`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6279) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6289)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6300)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6293)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6291)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6295) |
| [`mujoco/sensor/magnetometer`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6307) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6315)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6326)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6319)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6317)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6321) |
| [`mujoco/sensor/camprojection`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6359) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6381)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6371)、[`camera`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6376)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6385)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6383)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6387) |
| [`mujoco/sensor/rangefinder`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6331) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6343)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6354)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6347)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6345)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6349) |
| [`mujoco/sensor/jointpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6392) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6401)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6412)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6405)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6403)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6407) |
| [`mujoco/sensor/jointvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6419) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6427)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6438)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6431)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6429)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6433) |
| [`mujoco/sensor/tendonpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6445) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6452)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6463)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6456)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6454)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6458) |
| [`mujoco/sensor/tendonvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6469) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6477)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6488)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6481)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6479)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6483) |
| [`mujoco/sensor/actuatorpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6494) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6502)、[`actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6513)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6506)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6504)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6508) |
| [`mujoco/sensor/actuatorvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6519) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6526)、[`actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6537)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6530)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6528)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6532) |
| [`mujoco/sensor/actuatorfrc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6543) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6552)、[`actuator`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6563)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6556)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6554)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6558) |
| [`mujoco/sensor/jointactuatorfrc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6569) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6582)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6593)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6586)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6584)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6588) |
| [`mujoco/sensor/tendonactuatorfrc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6599) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6609)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6620)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6613)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6611)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6615) |
| [`mujoco/sensor/ballquat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6626) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6633)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6644)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6637)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6635)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6639) |
| [`mujoco/sensor/ballangvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6650) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6659)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6670)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6663)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6661)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6665) |
| [`mujoco/sensor/jointlimitpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6676) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6683)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6694)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6687)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6685)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6689) |
| [`mujoco/sensor/jointlimitvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6703) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6710)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6721)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6714)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6712)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6716) |
| [`mujoco/sensor/jointlimitfrc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6728) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6735)、[`joint`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6746)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6739)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6737)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6741) |
| [`mujoco/sensor/tendonlimitpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6753) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6760)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6771)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6764)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6762)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6766) |
| [`mujoco/sensor/tendonlimitvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6778) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6785)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6796)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6789)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6787)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6791) |
| [`mujoco/sensor/tendonlimitfrc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6803) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6810)、[`tendon`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6821)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6814)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6812)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6816) |
| [`mujoco/sensor/framepos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6828) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6836)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6847)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6854)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6859)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6866)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6840)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6838)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6842) |
| [`mujoco/sensor/framequat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6872) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6880)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6891)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6896)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6901)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6906)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6884)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6882)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6886) |
| [`mujoco/sensor/framexaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6912) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6920)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6931)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6936)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6941)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6946)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6924)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6922)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6926) |
| [`mujoco/sensor/frameyaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6952) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6960)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6971)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6976)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6981)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6986)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6964)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6962)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6966) |
| [`mujoco/sensor/framezaxis`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L6992) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7000)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7011)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7016)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7021)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7026)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7004)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7002)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7006) |
| [`mujoco/sensor/framelinvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7032) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7040)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7051)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7056)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7061)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7066)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7044)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7042)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7046) |
| [`mujoco/sensor/frameangvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7072) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7080)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7091)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7096)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7101)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7106)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7084)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7082)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7086) |
| [`mujoco/sensor/framelinacc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7112) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7122)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7133)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7138)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7126)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7124)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7128) |
| [`mujoco/sensor/frameangacc`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7144) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7154)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7165)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7170)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7158)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7156)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7160) |
| [`mujoco/sensor/subtreecom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7176) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7184)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7195)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7188)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7186)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7190) |
| [`mujoco/sensor/subtreelinvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7201) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7211)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7222)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7215)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7213)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7217) |
| [`mujoco/sensor/subtreeangmom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7228) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7238)、[`body`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7249)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7242)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7240)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7244) |
| [`mujoco/sensor/insidesite`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7255) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7263)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7286)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7274)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7280)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7267)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7265)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7269) |
| [`mujoco/sensor/distance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7330) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7365)、[`geom1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7345)、[`geom2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7350)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7355)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7360)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7338)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7367)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7369) |
| [`mujoco/sensor/normal`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7375) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7412)、[`geom1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7392)、[`geom2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7397)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7402)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7407)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7385)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7414)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7416) |
| [`mujoco/sensor/fromto`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7422) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7460)、[`geom1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7440)、[`geom2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7445)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7450)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7455)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7433)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7462)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7464) |
| [`mujoco/sensor/contact`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7470) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7604)、[`geom1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7507)、[`geom2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7508)、[`body1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7513)、[`body2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7514)、[`subtree1`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7519)、[`subtree2`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7520)、[`site`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7525)、[`num`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7531)、[`data`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7537)、[`reduce`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7583)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7599)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7608)†、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7606)† |
| [`mujoco/sensor/e_potential`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7649) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7656)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7660)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7658)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7662) |
| [`mujoco/sensor/e_kinetic`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7668) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7675)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7679)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7677)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7681) |
| [`mujoco/sensor/clock`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7687) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7694)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7698)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7696)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7700) |
| [`mujoco/sensor/user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7706) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7721)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7732)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7738)、[`datatype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7743)、[`needstage`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7750)、[`dim`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7756)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7725)、[`noise`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7723)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7727) |
| [`mujoco/sensor/tactile`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7613) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7642)、[`geom`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7632)、[`mesh`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7637)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7644) |
| [`mujoco/sensor/plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7762) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7779)、[`plugin`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7769)、[`instance`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7774)、[`cutoff`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7781)、[`objtype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7783)、[`objname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7785)、[`reftype`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7787)、[`refname`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7789)、[`user`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7791) |
| [`mujoco/sensor/plugin/config`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9212) | `*` | [`key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9223)、[`value`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L9230) |

### 关键帧 `keyframe`

| 标签路径 | 出现次数 | 属性名 |
| --- | --- | --- |
| [`mujoco/keyframe`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7800) | `*` | — |
| [`mujoco/keyframe/key`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7815) | `*` | [`name`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7825)、[`time`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7830)、[`qpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7835)、[`qvel`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7840)、[`act`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7845)、[`mpos`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7855)、[`mquat`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7860)、[`ctrl`](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/XMLreference.rst#L7850) |
