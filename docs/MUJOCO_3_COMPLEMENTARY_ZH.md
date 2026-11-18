# MuJoCo 3.x / 3.3.6 核心未翻译模块中文技术参考

本文件针对当前环境的 **MuJoCo 3.3.6** 版本，对照国内既有社区译本，系统性补充官方文档中缺失或滞后的核心章节。重点涵盖 **官方原生 Python 绑定**、**3.2+ 程序化建模引擎 `MjSpec`** 以及 **3.x 新增 XML 机制与仿真特性**。

概述与 MJCF 建模见 [3.3.6 中文概述](mujoco_zh/00_OVERVIEW.md) 和 [3.3.6 中文建模指南](mujoco_zh/01_MODELING.md)。本文件是先行增补，后续 Python、`MjSpec` 和动力学专章以同版官方文档和引擎实测为准。

---

## 模块一：原生 Python 绑定（`import mujoco`）核心指南

国内早期译本大多针对已废弃的第三方包装器 `mujoco-py`。从 MuJoCo 2.1.2 开源及 3.x 以来，Google DeepMind 提供了官方原生 Python 绑定。底层由 `pybind11` 直接映射 C 原生指针，兼具零拷贝性能与直接契约。

### 1. 核心对象与生命周期

| 对象 | 类型 | 说明与契约 |
| --- | --- | --- |
| `model` | `mujoco.MjModel` | **已编译的物理模型描述**。包含几何体、关节、质量分布、执行器及碰撞网格。普通物理步将模型用作输入，部分参数可修改，结构调整应通过 `MjSpec` 后重新编译。 |
| `data` | `mujoco.MjData` | **动态仿真状态与中间计算缓存**。包含广义坐标 `qpos`、广义速度 `qvel`、控制输入 `ctrl`、接触列表 `contact`、传感器数据 `sensordata` 等。 |

```python
import mujoco

# 从 MJCF XML 加载静态模型并分配动态状态内存
model = mujoco.MjModel.from_xml_path("scene.xml")
data = mujoco.MjData(model)
```

### 2. 命名访问（Named Access）与直接切片

MuJoCo 3.x 原生支持通过名称或切片访问底层数组，避免繁琐的手动 ID 索引转换：

```python
# 1. 状态量与控制量直接切片
mujoco.mj_resetData(model, data)  # 恢复模型初态，保留有效四元数
data.ctrl[0] = 0.5          # 执行器控制输入

# 2. 命名索引（返回具名包装对象或直接切片）
body_id = model.body("arm_link").id
geom_pos = data.geom("jaw_geom").xpos       # 几何体世界坐标 (x, y, z)
body_quat = data.body("base_link").xquat    # 刚体四元数 (w, x, y, z)
sensor_val = data.sensor("touch_sensor").data # 传感器读数

# 3. 几何变换矩阵 (3x3 旋转矩阵直接以展平格式提供)
rot_mat = data.body("arm_link").xmat.reshape(3, 3)
```

### 3. 物理仿真推进阶梯

MuJoCo 提供精细化的步进控制，用于控制器设计与前馈计算：

- `mujoco.mj_step(model, data)`：按模型所选积分器推进一个完整物理步，正常情况下时间递增 `model.opt.timestep`。
- `mujoco.mj_step1(model, data)`：执行位置和速度阶段，包括运动学、碰撞检测以及位置和速度级传感器，随后调用已注册的 `mjcb_control`。可在这里之后读取相应状态并设置控制量。
- `mujoco.mj_step2(model, data)`：计算执行器力、加速度和约束，更新加速度级传感器，再进行积分。3.3.6 的分步接口支持 `Euler`、`implicit` 和 `implicitfast`。若模型设为 `RK4`，分步接口实际采用 `Euler`。需要 `RK4` 时，使用 `mj_step` 并通过控制回调提供反馈控制。
- `mujoco.mj_forward(model, data)`：在不推进仿真时间的情况下重新计算派生量。直接改写 `qpos` 或 `qvel` 后，若要立即读取新的运动学、碰撞或传感器结果，先调用相应计算函数，例如 `mj_forward`。 [3.3.6 步进实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_forward.c#L1225)

标准控制推进循环范式：

```python
# 以已命名的单自由度 hinge 或 slide 关节为例
joint_id = model.joint("controlled_joint").id
actuator_id = model.actuator("controlled_motor").id
qpos_adr = model.jnt_qposadr[joint_id]
qvel_adr = model.jnt_dofadr[joint_id]

while data.time < target_time:
    # 阶段 1：运动学与碰撞已更新，读取传感器并计算控制律
    mujoco.mj_step1(model, data)
    
    # 示例：PD 控制器计算控制量
    target_qpos = 0.5
    current_qpos = data.qpos[qpos_adr]
    data.ctrl[actuator_id] = kp * (target_qpos - current_qpos) - kd * data.qvel[qvel_adr]
    
    # 阶段 2：执行积分计算，推进时间
    mujoco.mj_step2(model, data)
```

### 4. 内置原生查看器（Passive Viewer）

3.x 原生内置轻量查看器模块 `mujoco.viewer`，推荐采用被动模式（Passive Mode）以避免阻塞控制主线程：

```python
import time
import mujoco
import mujoco.viewer

model = mujoco.MjModel.from_xml_path("model.xml")
data = mujoco.MjData(model)

# launch_passive 在后台线程启动渲染窗口，主线程保有完全控制权
with mujoco.viewer.launch_passive(model, data) as viewer:
    while viewer.is_running():
        step_start = time.time()
        
        # 执行物理步
        mujoco.mj_step(model, data)
        
        # 将最新的状态同步至渲染界面
        viewer.sync()
        
        # 维持真实物理时间速率
        time_until_next_step = model.opt.timestep - (time.time() - step_start)
        if time_until_next_step > 0:
            time.sleep(time_until_next_step)
```

---

## 模块二：`MjSpec` 程序化动态建模手册（MuJoCo 3.2+ 核心特性）

MuJoCo 3.2 引入原生程序化建模 API，可以用 `MjSpec` 的类型化对象树创建和修改模型。 [模型编辑](https://mujoco.readthedocs.io/en/3.3.6/programming/modeledit.html)

### 1. 结构与生命周期

`MjSpec` 对应一个未编译的模型规格说明（中间表示）。其标准工作流程为：**构建/修改 Spec -> 编译为 MjModel -> 运行时仿真**。编译后 `MjSpec` 依然保留，可继续按需修改并重新编译。

```python
import mujoco

# 1. 构造：空 Spec、从 XML 文件载入或从字符串载入
spec = mujoco.MjSpec()
# spec = mujoco.MjSpec.from_file("base.xml")
# spec = mujoco.MjSpec.from_string("<mujoco>...</mujoco>")

spec.modelname = "procedural_arm"

# 2. 修改全局选项
spec.option.timestep = 0.002
spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST

# 3. 编译生成 MjModel
model = spec.compile()
data = mujoco.MjData(model)
```

### 2. 动态向拓扑树添加元素

`MjSpec` 将世界体表示为 `spec.worldbody`，支持级联创建刚体、关节、几何体与执行器：

```python
# 添加刚体 (Body)
table_body = spec.worldbody.add_body(
    pos=[0.5, 0.0, 0.4],
    quat=[1.0, 0.0, 0.0, 0.0]
)

# 向刚体添加碰撞/渲染几何体 (Geom)
table_geom = table_body.add_geom(
    name="table_top",
    type=mujoco.mjtGeom.mjGEOM_BOX,
    size=[0.4, 0.6, 0.02], # 半长、半宽、半高
    rgba=[0.8, 0.6, 0.4, 1.0],
    condim=3,              # 接触维度：3代表包含滑动摩擦
    friction=[0.7, 0.005, 0.0001]
)

# 添加自由度关节 (Joint)
box_body = spec.worldbody.add_body(pos=[0.5, 0.0, 0.45])
box_body.add_joint(
    name="box_free",
    type=mujoco.mjtJoint.mjJNT_FREE # 6自由度浮动关节
)
box_body.add_geom(
    name="box_geom",
    type=mujoco.mjtGeom.mjGEOM_BOX,
    size=[0.03, 0.03, 0.03],
    density=1000.0, # 密度，由 MuJoCo 自动根据体积计算质量与惯性张量
    rgba=[0.1, 0.8, 0.2, 1.0]
)

# 添加执行器 (Actuator)
# 驱动已存在的特定受控关节
motor = spec.add_actuator(
    name="shoulder_motor",
    trntype=mujoco.mjtTrn.mjTRN_JOINT,
    target="shoulder_joint",
    ctrlrange=[-10.0, 10.0]
)
```

### 3. 子模型拼接与挂载（Attachments）

在机器人研究（如更换手爪、向场景动态加载工件）中，`attach_body` 允许将预制的子模型树无缝接入宿主树的特定位置（Frame/Body/Site）：

```python
# 加载基座场景与机械臂末端夹爪
scene_spec = mujoco.MjSpec.from_file("scene.xml")
gripper_spec = mujoco.MjSpec.from_file("robotiq_gripper.xml")

# 找到宿主挂载点和夹爪模型中的根 body
flange_site = scene_spec.site("flange_mount")
gripper_root = gripper_spec.body("gripper_root")

# 将夹爪挂载到该 Site 上（支持可选的前缀命名空间，防止名称冲突）
flange_site.attach_body(gripper_root, prefix="gripper_")

# 重新编译为一体化物理模型
full_model = scene_spec.compile()
```

---

## 模块三：MuJoCo 3.x 物理求解器与 XML 新特性

### 1. `implicitfast` 积分器

MuJoCo 3.3.6 的 MJCF 默认积分器为 `Euler`。设置 `integrator="implicitfast"` 可使用快速速度隐式积分。`implicit` 和 `implicitfast` 都使用相对于速度的力导数近似。`implicitfast` 省略 RNE 计算的向心力和科里奥利力的速度导数，并将导数矩阵对称化，从而采用更快的分解。两者均省略约束力的导数。实际步长应结合模型和约束参数验证。 [数值积分](https://mujoco.readthedocs.io/en/3.3.6/computation/index.html#numerical-integration) · [3.3.6 积分器默认值](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#option-integrator)

### 2. 插件体系（`<plugin>`）

MuJoCo 3.x 引入了完全解耦的 C/C++ 动态链接插件机制，允许用户在不修改核心引擎的前提下注册自定义执行器、传感器、非线性阻尼器或隐式弹性力模型：

```xml
<mujoco>
  <extension>
    <!-- 声明模型使用的已注册插件。 -->
    <plugin plugin="mujoco.elasticity.cable"/>
  </extension>

  <worldbody>
    <body name="flexible_rope">
      <!-- 在复合组件中激活对应插件实例 -->
      <composite type="cable" curve="s" count="20 1 1" size="1">
        <plugin plugin="mujoco.elasticity.cable">
          <config key="twist" value="1e3"/>
          <config key="bend" value="1e3"/>
        </plugin>
        <joint kind="main" damping="0.01"/>
        <geom type="capsule" size="0.005"/>
      </composite>
    </body>
  </worldbody>
</mujoco>
```

### 3. 接触软度参数与平滑化调优

对于机器人推物与抓取任务，接触参数推荐配置原则：
- **`solref`**：`[timeconst, dampratio]`。
  - `timeconst`（时间常数）：限制接触穿透恢复的反应速度。默认 `0.02`。推物时若物体剧烈弹跳抖动，可增大至 `0.04 ~ 0.06` 获得更柔和的恢复。
  - `dampratio`（阻尼比）：通常设为 `1.0`（临界阻尼），防止接触接触面反复震荡。
- **`solimp`**：`[d0, dwidth, width, midpoint, power]`。控制接触约束阻抗随残差变化的过渡曲线。
  - 调优接触刚度时，若接触边界不稳定，可适当放宽 `width`（如从默认 `0.001` 增至 `0.005`），使法向反作用力沿接触法线更加平滑。
