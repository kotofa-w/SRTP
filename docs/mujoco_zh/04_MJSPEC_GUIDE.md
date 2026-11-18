# MuJoCo 3.3.6 MjSpec 程序化建模

本章依据 MuJoCo **3.3.6** 的 Model Editing 与 Python Model editing 文档译编，补充可运行的 Python 案例。`MjSpec` 对应原生 `mjSpec`，元素对象对应 `mjsBody`、`mjsGeom` 等；这些标识符保持英文。上游采用 Apache 2.0 许可。 [Model Editing](https://mujoco.readthedocs.io/en/3.3.6/programming/modeledit.html) · [Python Model editing](https://mujoco.readthedocs.io/en/3.3.6/python.html#model-editing) · [固定源文](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/programming/modeledit.rst) · [Python 源文](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/python.rst) · [许可](LICENSE)

## 规格、编译模型和仿真状态

从 3.2.0 起，MuJoCo 提供程序化模型编辑 API。3.3.6 官方称其功能完整、建议一般使用，但仍可能存在新 API 的潜在缺陷。`mjSpec` 与 MJCF 对应，MuJoCo 自己的 MJCF、URDF 解析器也通过这套 API 构造模型。

传统 `mj_loadXML` 把解析和编译包装为一步；`MjSpec` 将两者拆开：读取或创建规格，增删改元素，再编译。编译后规格仍可编辑，但更改不会自动传入已经存在的模型。

| 层次 | 内容 | 改动生效方式 |
| --- | --- | --- |
| `MjSpec` | 可编辑的模型树、属性、默认类、资产及跨元素引用 | `compile()` 或 `recompile()` |
| `MjModel` | 编译后的拓扑、尺寸、质量和参数数组 | 少量运行参数可直接调整；结构改动回到规格层 |
| `MjData` | 与模型尺寸兼容的状态、接触和动力学缓存 | 步进、状态 API、重新编译的状态映射 |

程序化编辑是**模型编辑**，不是运行时直接扩容 `model.body_pos` 或 `data.qpos`。可视化调试几何体则放入查看器 `user_scn`，不必因此修改物理模型。

## 构造与内存资产

三种构造入口为 `mujoco.MjSpec()`、`MjSpec.from_string(xml, assets=...)`、`MjSpec.from_file(path, assets=...)`。后两者是构造工厂，不是把 XML 重新灌入现有规格的方法。`assets` 为从名称到 bytes 的字典；XML 里引用的 include、网格或纹理可从中解析。

`spec.option` 对应物理选项，`spec.compiler` 对应编译选项；名称并不总与 MJCF 一致，例如 XML 的 `angle="degree"` 在规格中对应 `spec.compiler.degree=True`。直接编辑姿态和角度时要确认单位与编译器选项，不机械套用 XML 字符串属性。

```python
import mujoco

spec = mujoco.MjSpec()
spec.modelname = "procedural_scene"
spec.option.timestep = 0.002
spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
spec.compiler.degree = False
model = spec.compile()
data = mujoco.MjData(model)
assert model.opt.timestep == 0.002
```

## 创建元素与属性契约

元素由规格或所属 body 的 `add_*` 方法返回，不能随意实例化孤立元素。`worldbody.add_body()` 添加刚体，body 上的 `add_joint()`、`add_geom()`、`add_site()` 添加树内元素；`spec.add_actuator()`、`spec.add_sensor()` 等创建树外元素。属性既可作为关键字给构造方法，也可在返回对象上设置。

`pos`、`quat`、`rgba`、`size` 等通常是数值向量；`type` 等字段使用相应枚举。`box` 的 `size` 是半长、半宽、半高；free joint 只应放在世界体的直接子 body 上。有关元素和属性的物理含义见 [MJCF 建模](01_MODELING.md) 与 [XML 属性参考](02_XML_REFERENCE.md)，Python 编辑不绕过编译器的惯量、引用和拓扑合法性检查。

### 独立案例：带传感器的受控摆

以下完整脚本不依赖 XML 文件、GUI 或外部资产，展示规格构建、执行器引用、绑定和保存回读。

```python
import mujoco
import numpy as np

spec = mujoco.MjSpec()
spec.modelname = "spec_pendulum"
spec.option.timestep = 0.002
spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
arm = spec.worldbody.add_body(name="arm", pos=[0, 0, 1])
joint = arm.add_joint(name="hinge", type=mujoco.mjtJoint.mjJNT_HINGE,
                      axis=[0, 1, 0], damping=0.1)
geom = arm.add_geom(name="rod", type=mujoco.mjtGeom.mjGEOM_CAPSULE,
                    fromto=[0, 0, 0, 0, 0, -0.5], size=[0.03, 0, 0], mass=1)
spec.add_actuator(name="motor", trntype=mujoco.mjtTrn.mjTRN_JOINT,
                  target="hinge", ctrllimited=True, ctrlrange=[-2, 2])
spec.add_sensor(name="angle", type=mujoco.mjtSensor.mjSENS_JOINTPOS,
                objtype=mujoco.mjtObj.mjOBJ_JOINT, objname="hinge")
model = spec.compile()
data = mujoco.MjData(model)
data.bind(joint).qpos[0] = 0.2
mujoco.mj_forward(model, data)
for _ in range(100):
    data.ctrl[0] = -data.bind(joint).qpos[0]
    mujoco.mj_step(model, data)
mujoco.mj_forward(model, data)
assert np.isclose(data.time, 0.2)
assert np.isfinite(data.bind(geom).xpos).all()
assert model.bind(geom).id == model.geom("rod").id
xml = spec.to_xml()
roundtrip = mujoco.MjSpec.from_string(xml).compile()
assert (roundtrip.nq, roundtrip.nv, roundtrip.nu) == (1, 1, 1)
print(mujoco.__version__, data.time, data.qpos.copy())
```

`add_actuator` 的 `target` 是传动目标名称，不是直接保存 Python joint 对象。默认 general actuator 的参数按引擎默认值初始化；若要 position、velocity 等快捷执行器的行为，须正确设置增益、偏置和动力学字段，不能只更改名称。显式填写 `ctrllimited=True` 可避免把控制区间与限幅开关混为一谈。

## 查找、遍历与删除

`spec.body(name)`、`spec.joint(name)`、`spec.geom(name)`、`spec.site(name)` 等返回元素，未找到时返回 `None`。这与已编译模型/数据的命名访问器行为不同；修改前应先判断查找是否成功。

规格级复数属性返回所有对应元素，支持：`sites`、`geoms`、`joints`、`lights`、`cameras`、`bodies`、`frames`、`materials`、`meshes`、`pairs`、`equalities`、`tendons`、`actuators`、`skins`、`textures`、`texts`、`tuples`、`flexes`、`hfields`、`keys`、`numerics`、`excludes`、`sensors`、`plugins`。body 的复数属性只列直接子元素，例如 `body.geoms` 不包含孙 body 的 geom。`body.find_all("site")` 或 `body.find_all(mujoco.mjtObj.mjOBJ_SITE)` 搜索整棵子树；`element.parent` 返回所属父 body，frame 和 body 也可查询。

删除使用 `spec.delete(element)`。官方 Python 文档对引用清理给出了广泛描述；本次 3.3.6 实测直接删除 joint 后，引用它的 actuator 仍可被查询，因此不能依赖任意单元素删除都自动修复全部引用。删除单元素后须检查引用并编译验证，必要时显式删除相应引用元素。删除 body 或 default 时会递归删除子元素；本次实测删除 body 子树会清理关联的传感器和执行器。不要在删除后继续使用原元素包装器或其绑定数组；重新查询和编译后获取新对象。

下面接续受控摆案例，演示直接子元素与子树查询，以及删除时处理引用：

```python
assert arm.parent == spec.worldbody
assert len(arm.geoms) == 1
assert len(spec.worldbody.find_all("geom")) == 1
assert spec.geom("missing") is None
spec.delete(arm)
assert spec.joint("hinge") is None
assert spec.actuator("motor") is None
assert spec.sensor("angle") is None
static_model = spec.compile()
assert static_model.nq == static_model.nu == 0
```

## 默认类的应用时机

默认类保存一组 dummy 元素，创建实际元素时把这些值用于初始化。程序化创建元素时，应显式把默认类传给构造方法。3.3.6 中，**之后修改默认类不会追溯更新已创建元素**。这不是 CSS 式实时继承。

以下完整案例展示同一个默认类在不同创建时刻产生不同结果：

```python
import mujoco

spec = mujoco.MjSpec()
defaults = spec.default
defaults.geom.type = mujoco.mjtGeom.mjGEOM_BOX
defaults.geom.size = [0.1, 0.1, 0.1]
defaults.geom.rgba = [1, 0, 0, 1]
first = spec.worldbody.add_geom(defaults, name="first")
defaults.geom.rgba = [0, 1, 0, 1]
second = spec.worldbody.add_geom(defaults, name="second", pos=[0.3, 0, 0])
model = spec.compile()
assert list(model.geom("first").rgba) == [1, 0, 0, 1]
assert list(model.geom("second").rgba) == [0, 1, 0, 1]
```

XML 解析会按 MJCF 默认类规则初始化元素；从 XML 载入后继续改 dummy 元素也不会自动重新应用所有默认值。若要改变现有实例，应明确编辑这些实际元素。保存 XML 时会考虑默认类并压缩重复值；文本组织可能变化，不能用原始 XML 字符串逐字相等判断模型是否等价。

## 子模型装配：frame、site 与命名空间

装配把另一规格的 body 子树或 frame 加到宿主，并一并处理相关资产与树外引用，例如执行器和传感器。`prefix`、`suffix` 用来给附加元素及相关引用重命名，降低重复装配造成的名称冲突。它们不保证任意已有命名都天然无冲突，编译仍是必要检查。

| Python 入口 | 装配方向 |
| --- | --- |
| `parent_frame.attach_body(child_body, prefix, suffix)` | 将子 body 接到宿主 frame |
| `parent_site.attach_body(child_body, prefix, suffix)` | 将子 body 接到宿主 site |
| `parent_body.attach_frame(child_frame, prefix, suffix)` | 将子 frame 接到宿主 body |
| `parent.attach(child, site=site, prefix=..., suffix=...)` | 整个子规格的 worldbody 转为 frame，接到宿主 site |
| `parent.attach(child, frame=frame, prefix=..., suffix=...)` | 整个子规格的 worldbody 转为 frame，接到宿主 frame |

`site`、`frame` 可用宿主中的名称或元素对象指定。3.3.6 Python 源文在这两项的文字中误写为属于 child；其紧随的例子与实际 API 均使用 **parent 的挂载点**，本章按实测修正。源文 body/frame 示例的接收者命名也有笔误，本表明确实际方向。

默认 `copy_during_attach=False`，采用共享/移动式装配：子元素引用在父规格中仍有效，后续修改它会影响父规格；通过引用附加后，child 不能再作为独立模型编译。若需要模板复用与独立副本，装配前设置**宿主** `parent.copy_during_attach=True`。XML 的 `<attach>` 与 `<replicate>` 在解析时采用深复制，不要把 XML 的行为直接当作 Python 默认行为。

### 独立案例：重复装配并保留子模板

```python
import mujoco
import numpy as np

parent = mujoco.MjSpec()
parent.copy_during_attach = True
parent.worldbody.add_site(name="left", pos=[-0.3, 0, 0])
parent.worldbody.add_site(name="right", pos=[0.3, 0, 0])
child = mujoco.MjSpec.from_string("""
<mujoco><worldbody><body name="link">
 <joint name="hinge" type="hinge"/>
 <geom name="shape" type="sphere" size=".05" mass="1"/>
</body></worldbody>
<actuator><motor name="motor" joint="hinge"/></actuator>
</mujoco>
""")
parent.attach(child, site="left", prefix="left_")
parent.attach(child, site="right", prefix="right_")
child.geom("shape").rgba = [1, 0, 0, 1]
model = parent.compile()
assert model.nq == model.nu == 2
assert model.actuator("left_motor").id != model.actuator("right_motor").id
assert np.allclose(model.body("left_link").pos, [-0.3, 0, 0])
assert np.allclose(model.body("right_link").pos, [0.3, 0, 0])
assert not np.allclose(model.geom("left_shape").rgba, [1, 0, 0, 1])
assert child.compile().nu == 1
print(model.nbody, model.nq, model.nu)
```

deep copy 下，原 child 元素不指向父规格副本；应通过 `parent.geom("left_shape")` 等名称取得父中的元素。不同规格的编译选项会随装配保留：例如父使用弧度、子使用角度时，子属性按子编译选项解释，不能未经检查把所有值按父单位重新计算。 [Attachment](https://mujoco.readthedocs.io/en/3.3.6/programming/modeledit.html#attachment)

## 编译、重编译与状态延续

`spec.compile()` 返回新 `MjModel`，不会把旧 `MjData` 自动调整到新尺寸。若不需延续状态，创建新的 `MjData(new_model)` 即可。

C 的 `mj_recompile` 原地更新模型和数据并保留可映射状态；**Python 的 `spec.recompile(model, data)` 返回新的 `(model, data)`**，以避免旧 Python 视图出现悬空引用。必须接收返回值；旧对象仍属于旧模型，不能继续用旧关节地址或缓存视图控制新模型。新元素获得相应初态，已有元素状态按引擎规则映射；不要把该功能当作可无条件保留所有派生缓存、外部控制器缓存或任意拓扑改名语义的保证。

以下独立案例让摆先运动，再增加静态场景体，并确认已有时间、关节位置和速度延续：

```python
import mujoco
import numpy as np

spec = mujoco.MjSpec.from_string("""
<mujoco><worldbody><body name="arm" pos="0 0 1">
 <joint name="hinge"/><geom type="capsule"
 fromto="0 0 0 0 0 -.5" size=".03" mass="1"/>
</body></worldbody></mujoco>
""")
model = spec.compile()
data = mujoco.MjData(model)
data.joint("hinge").qvel[0] = 0.2
mujoco.mj_step(model, data, nstep=20)
old_model, old_data = model, data
old_time = data.time
old_qpos, old_qvel = data.qpos.copy(), data.qvel.copy()
obstacle = spec.worldbody.add_body(name="obstacle", pos=[2, 0, 0])
obstacle.add_geom(type=mujoco.mjtGeom.mjGEOM_BOX, size=[.1, .1, .1])
model, data = spec.recompile(model, data)
assert model is not old_model and data is not old_data
assert model.nbody == old_model.nbody + 1
assert np.isclose(data.time, old_time)
assert np.allclose(data.qpos, old_qpos)
assert np.allclose(data.qvel, old_qvel)
mujoco.mj_forward(model, data)
mujoco.mj_step(model, data)
assert data.time > old_time
```

存在 viewer、Renderer 或其他原生资源时，不应只替换 Python 局部变量就假设资源自动换模型。先安全停止相关访问，重新创建或按对应接口重新绑定模型；本章没有承诺原生 passive viewer 支持任意运行中拓扑热更。建模失败时保留旧的有效模型与数据，修正规格后再编译；不要提前覆盖或丢弃唯一有效状态。

## 从元素直接绑定到编译数组

`model.bind(spec_element)` 和 `data.bind(spec_element)` 将规格中的 `mjs` 元素关联到编译模型、数据的访问器。例如 `data.bind(joint).qpos`、`data.bind(geom).xpos`、`model.bind(geom).rgba`，避免手动管理名字和 ID。

这要求模型/数据确实来自相应规格。**自上次编译后若已增删规格元素，不能继续使用旧模型进行绑定；3.3.6 会报错。** 应重编译后重新取得绑定视图。修改普通属性也不会自动反映到已编译模型，仍需选择编辑模型参数或重新编译。不要把绑定误解为两层之间的双向自动同步。

`dm_control` 的 `PyMJCF` 提供类似的构建与绑定概念；原生 API 无需额外 Physics helper。官方给出的约两个数量级建模速度差来自其特定比较，不是本项目针对任何模型的性能保证。迁移时仍要重新核对默认类、装配所有权、名称和资产契约。

## XML、ZIP 与网格生成

编译成功后用 `spec.to_xml()` 得到 XML 字符串。它反映规格和默认类，不会自动把运行中的 `data.qpos` 写成新初态。写文件可用标准库 `Path(...).write_text(xml, encoding="utf-8")`，写前按项目要求选择防覆盖路径。XML 字符串本身不包含所有外部资产字节。

`spec.to_zip(file)` 将规格及资产序列化；`MjSpec.from_zip(file)` 读回，`file` 可以是路径或文件对象。下例不产生磁盘文件，接在任意已编译规格后执行：

```python
import io

buffer = io.BytesIO()
spec.to_zip(buffer)
buffer.seek(0)
restored = mujoco.MjSpec.from_zip(buffer)
restored_model = restored.compile()
assert restored_model.nq == model.nq
assert restored_model.nbody == model.nbody
```

内置网格构造方法对应 MJCF `mesh/builtin` 语义，例如：

```python
mesh_spec = mujoco.MjSpec()
mesh = mesh_spec.add_mesh(name="pentagonal_cone")
mesh.make_cone(nedge=5, radius=1)
mesh_spec.worldbody.add_geom(type=mujoco.mjtGeom.mjGEOM_MESH,
                              meshname="pentagonal_cone")
mesh_model = mesh_spec.compile()
assert mesh_model.nmesh == 1
```

更多生成方法及边界参数以 [3.3.6 specs_test.py](https://github.com/google-deepmind/mujoco/blob/3.3.6/python/mujoco/specs_test.py) 和同版 MJCF 字典为准，不从新版本教程推断本版接口。

## 生命周期与常见错误

C 中规格拥有所有元素，元素由库创建并在 `mj_deleteSpec` 时释放，调用者只负责释放规格自身；可变长字符串与向量通过 C getter/setter 或 C++ 类型访问。Python 负责包装器资源管理，仍需尊重元素所属规格和装配引用关系。保持宿主、模板及相关包装器的明确生命周期，不尝试手动释放内部指针。

| 现象 | 检查与处理 |
| --- | --- |
| 改了 `spec`，运行结果未变 | 原模型没有自动更新；编译并使用新模型/数据 |
| 重编译后旧索引控制错关节 | 重新获取 ID、地址、bind 视图和控制器映射 |
| attach 后名称重复 | 为每个装配实例设置唯一 prefix/suffix，核对跨元素引用 |
| 修改子模板影响宿主 | 检查是否采用默认共享装配；独立实例使用 deep copy |
| 改 default 不影响已有 geom | 默认值在元素创建时初始化，显式编辑现有元素 |
| `to_xml()` 尚不能保存 | 先成功编译，并处理编译错误 |
| 删除 body 后传感器也消失 | 子树引用清理是预期行为，重新检查实际所需元素 |
| 新 body 编译报惯量问题 | 有自由度的 body 需要合法质量与惯量；检查 geom 与惯性配置 |

## 本章验证范围

本阶段在 WSL MuJoCo 3.3.6 实跑构造、受控摆、命名查找、绑定、子树遍历、删除及引用清理、默认类初始化、父 site 深复制双装配、XML 回读、保留状态的 Python 重编译、内存 ZIP 回读和内置网格生成。验证不涉及 GUI、外部网格/纹理文件、全部元素类型、真实机器人或 viewer 拓扑热更新。示例的结论限于所述小模型，不扩展为对所有模型组合的兼容性保证。
