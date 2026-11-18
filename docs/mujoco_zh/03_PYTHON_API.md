# MuJoCo 3.3.6 原生 Python 绑定

本章依据 Google DeepMind MuJoCo **3.3.6** 的 Python 文档译编，保留类名、函数名、枚举和数组名。它覆盖官方 Python 章的主要接口与运行契约；程序化建模另见 [MjSpec 指南](04_MJSPEC_GUIDE.md)。上游采用 Apache 2.0 许可。 [官方 Python](https://mujoco.readthedocs.io/en/3.3.6/python.html) · [固定版本源文](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/python.rst) · [API Reference](https://mujoco.readthedocs.io/en/3.3.6/APIreference/index.html) · [许可](LICENSE)

## 绑定的定位与安装

`mujoco` 是用 C++ 和 `pybind11` 实现的官方低层绑定，尽量直接暴露 MuJoCo 的结构体和函数。参数顺序通常跟随 C API，因此 C API Reference 也适用于 Python；本章说明 Python 在构造、数组、内存和异常上的差异。`dm_control` 使用这个包，但它的高级环境抽象不属于原生绑定。`mujoco-py` 是另一个包，旧教程中的 `MjSim` 不能直接用于这里。

在需要独立安装的 Python 环境中固定版本：

```sh
python -m pip install "mujoco==3.3.6"
python -c "import mujoco; print(mujoco.__version__, mujoco.mj_versionString())"
```

包内已经附带 MuJoCo 动态库，无需另装引擎。已有项目环境应先核对版本，不必重复安装。本项目离线示例使用 WSL 的 `~/projects/lekiwi/.venv/bin/python`，实测包和引擎均为 `3.3.6`。

## 结构体、模型和状态

C 的 `mjData` 在 Python 中叫 `mujoco.MjData`，类似地有 `MjOption`、`MjvCamera`、`MjvScene` 等。存在 `mj_defaultFoo` 时，Python 构造器自动调用默认初始化；其他普通结构体按零初始化。需要模型或容量的构造器提供相应重载，例如 `mujoco.MjvScene(model, maxgeom=1000)`。Python 对象销毁时自动释放其拥有的原生资源，用户不调用 C 的 `mj_deleteData` 或 `mj_freeScene`。

`MjModel` 不通过普通构造器创建，而由以下静态工厂返回：

| 工厂 | 输入 |
| --- | --- |
| `MjModel.from_xml_string(xml, assets=None)` | MJCF/URDF XML 字符串及可选内存资产 |
| `MjModel.from_xml_path(path, assets=None)` | XML 文件路径及可选内存资产 |
| `MjModel.from_binary_path(path, assets=None)` | MJB 文件路径及可选虚拟文件系统 |

`assets` 是 `dict[str, bytes]`，键是被模型引用的文件名或路径，值是实际文件内容，绑定会转换为虚拟文件系统。它不是 `MjModel` 上可任意挂接的资产属性。

`MjModel` 保存已编译的尺寸、拓扑和物理参数；它不是完全只读，诸如颜色和若干数值参数可以调整，但改变拓扑、数组尺寸或需要编译期推导的属性应编辑 `MjSpec` 后重编译。`MjData(model)` 为一个兼容模型分配状态和计算缓存。同一只读模型可以配合多个独立 `MjData`；不能因为 Python 释放 GIL 就让多个线程同时写同一个 `MjData`。

### 数组视图与副本

绑定尽量直接返回 MuJoCo 内存的 NumPy 视图，`mj_step` 等函数原地改写这些内存。`saved = data.qpos` 和 `saved = data.qpos[:]` 均不保存历史快照；记录轨迹应使用 `.copy()`。给切片赋值可修改原数组，而把 Python 变量改绑到新数组不会修改 MuJoCo。

| 数组 | 含义与尺寸 |
| --- | --- |
| `data.qpos` | 广义位置，长度 `model.nq` |
| `data.qvel`、`data.qacc` | 广义速度、加速度，长度 `model.nv` |
| `data.ctrl` | 控制输入，长度 `model.nu`，不保证等同于关节力矩 |
| `data.act` | 有状态执行器的激活动力学状态，长度 `model.na` |
| `data.sensordata` | 传感器输出，长度 `model.nsensordata` |
| `data.xpos`、`data.geom_xpos` | body、geom 的世界位置；属于派生缓存 |

`qpos` 和 `qvel` 不一定等长：free joint 占 7 个位置分量和 6 个速度分量；ball joint 占 4 个位置分量和 3 个速度分量。四元数顺序为 `(w, x, y, z)`，不能用全零 `qpos` 初始化浮动体。优先调用 `mj_resetData` 恢复模型初态。

## 函数、枚举与数组参数

函数保持原名，例如 `mujoco.mj_forward(model, data)`。多数参数与 C 声明同序，也支持相同参数名的关键字。输入数组可以是 NumPy 数组或可转换的序列；写回输出必须提供可写的 NumPy 数组。C 接口中的动态数组长度参数在绑定能够从数组推断时被省略，具体以 Python 签名为准。

例如 `mj_jac` 的 Python 调用为 `mujoco.mj_jac(model, data, jacp, jacr, point, body)`，两个 Jacobian 输出使用形状 `(3, model.nv)` 的数组。不要把 C 文档里所有长度参数机械照搬到 Python。

枚举写成 `mujoco.mjtObj.mjOBJ_SITE`、`mujoco.mjtIntegrator.mjINT_IMPLICITFAST`；常量直接位于模块下，例如 `mujoco.mjVISSTRING`。进入原生 MuJoCo 函数前绑定释放 GIL，返回后重新获得；这不加速普通 Python 循环。`mj_step(model, data, nstep=20)` 连续调用底层步进 20 次，中间不返回 Python 或反复获取 GIL；默认 `nstep=1`。若每一步需要由 Python 计算不同控制量，应逐步调用，或采用控制回调。

## 独立示例：加载、命名访问与控制

以下示例不依赖 GUI 或外部资产，整个代码块可保存为 Python 脚本运行。它还展示了 `assets` 中的 MJCF include。

```python
import mujoco
import numpy as np

xml = """
<mujoco model="python_pendulum">
  <option timestep="0.002" integrator="implicitfast"/>
  <include file="arm.xml"/>
  <actuator><motor name="motor" joint="hinge" ctrllimited="true"
                   ctrlrange="-2 2"/></actuator>
  <sensor><jointpos name="angle" joint="hinge"/></sensor>
</mujoco>
"""
assets = {"arm.xml": b"""
<mujocoinclude><worldbody><body name="arm" pos="0 0 1">
  <joint name="hinge" type="hinge" axis="0 1 0" damping="0.1"/>
  <geom name="rod" type="capsule" fromto="0 0 0 0 0 -0.5"
        size="0.03" mass="1"/>
</body></worldbody></mujocoinclude>
"""}
model = mujoco.MjModel.from_xml_string(xml, assets)
data = mujoco.MjData(model)
mujoco.mj_resetData(model, data)
data.joint("hinge").qpos[0] = 0.2
mujoco.mj_forward(model, data)
positions = [data.body("arm").xpos.copy()]
for _ in range(500):
    mujoco.mj_step1(model, data)
    angle = data.joint("hinge").qpos[0]
    speed = data.joint("hinge").qvel[0]
    data.actuator("motor").ctrl[0] = np.clip(-5 * angle - speed, -2, 2)
    mujoco.mj_step2(model, data)
# 积分后刷新派生量，再读取最终几何位置和传感器值。
mujoco.mj_forward(model, data)
positions.append(data.body("arm").xpos.copy())
assert np.isclose(data.time, 1.0)
assert np.isfinite(data.qpos).all()
assert np.isclose(data.sensor("angle").data[0], data.qpos[0])
print(mujoco.__version__, data.time, data.qpos.copy())
```

### 命名访问规则

`model.geom("rod")` 返回该 geom 的访问器；`.id`、`.name` 对应数字 ID 和名称，`.rgba` 对应 `model.geom_rgba[id]` 的视图。`data.geom("rod").xpos` 对应世界坐标。访问器也接受整数 ID，例如 `model.geom(0).name`。查询名称的复杂度为 (O(1))，与实体总数无关。

`data.joint("hinge").qpos` 和 `.qvel` 自动按关节类型选取相应长度。手动索引时，位置用 `model.jnt_qposadr[joint_id]`，速度用 `model.jnt_dofadr[joint_id]`，两者不能混用。可以调用 `mj_name2id` 和 `mj_id2name` 获取原生映射；名称不存在时要处理查找失败，不能把负 ID 当作有效数组下标。

命名类别包括 `body`、`jnt/joint`、`geom`、`site`、`camera/cam`、`light`、`mesh`、`skin`、`hfield`、`texture/tex`、`material/mat`、`pair`、`exclude`、`eq/equality`、`tendon/ten`、`actuator`、`sensor`、`numeric`、`text`、`tuple`、`key/keyframe`。不同类别暴露的字段由对应模型/数据数组决定，并非每个访问器都有 `qpos` 或 `xpos`。 [Named access](https://mujoco.readthedocs.io/en/3.3.6/python.html#named-access)

### 推进与派生量

`mj_step` 根据 `model.opt.integrator` 推进一步。`mj_forward` 在当前状态计算动力学、运动学和传感器等派生量，不增加时间。直接改写状态后，缓存不会自动更新；采样末态几何位置时也应确认派生量对应的状态时刻。

分步控制先调用 `mj_step1` 计算位置/速度阶段，再读状态、写 `ctrl`，最后调用 `mj_step2`。**3.3.6 的分步接口支持 Euler、implicit、implicitfast；选择 RK4 时分步接口使用 Euler。** 要保留 RK4 的多次中间状态反馈，应使用 `mj_step` 和 `mjcb_control`。`mj_step1` 本身也会调用已安装的控制回调，因此不要意外让两套控制律互相覆盖。 [固定版本步进实现](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_forward.c)

## 交互查看器

`mujoco.viewer` 与原生 `simulate` 共享查看器代码。三种入口的控制权不同：

| 入口 | 行为 |
| --- | --- |
| `mujoco.viewer.launch()` | 阻塞，打开空会话，可拖入模型 |
| `launch(model)` | 阻塞，内部创建 `MjData` 并管理物理循环 |
| `launch(model, data)` | 阻塞，直接使用传入状态，退出后状态已改变 |
| `launch_passive(model, data)` | 非阻塞，脚本负责物理推进和计时 |
| `python -m mujoco.viewer --mjcf=scene.xml` | 从命令行启动 managed viewer |

managed viewer 适合控制由物理回调或插件执行、需要由查看器维持物理循环的场景。passive viewer 中，GUI 输入不会自动作用于用户物理状态，必须调用 `sync()`。

### Passive viewer 完整示例（需要桌面）

下面是独立 GUI 示例，不依赖前一个代码块。它最多运行 10 秒；空格切换暂停。macOS 必须通过 `mjpython script.py` 运行，以满足渲染主线程限制；Linux/Windows 使用普通 Python。

```python
import threading
import time
import mujoco
import mujoco.viewer

model = mujoco.MjModel.from_xml_string("""
<mujoco><worldbody><light pos="0 0 3"/>
<geom type="plane" size="2 2 .1"/>
<body pos="0 0 1"><freejoint/>
<geom type="sphere" size=".1" mass="1"/></body>
</worldbody></mujoco>
""")
data = mujoco.MjData(model)
paused = threading.Event()

def key_callback(keycode):
    if keycode == 32:
        if paused.is_set():
            paused.clear()
        else:
            paused.set()

with mujoco.viewer.launch_passive(
    model, data, key_callback=key_callback,
    show_left_ui=True, show_right_ui=True,
) as viewer:
    start = time.monotonic()
    while viewer.is_running() and time.monotonic() - start < 10:
        step_start = time.monotonic()
        with viewer.lock():
            if not paused.is_set():
                mujoco.mj_step(model, data)
            viewer.opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTPOINT] = 1
        viewer.sync()
        time.sleep(max(0, model.opt.timestep - (time.monotonic() - step_start)))
```

这个简单 sleep 循环会相对墙钟漂移，不能作为严格实时控制的时序保证。暂停期间仍调用 `sync()`，使 GUI 输入与窗口保持响应。

### 句柄、锁与同步

句柄的 `cam`、`opt`、`pert` 分别对应 `mjvCamera`、`mjvOption`、`mjvPerturb`。修改这些可视化对象和共享场景时用 `with viewer.lock():`。官方说明 passive viewer 在 `sync()` 之外不访问用户的 `MjModel`/`MjData`，因此单线程脚本可在两次同步之间推进物理而不持续持锁；上例将相关修改统一放在短锁区，锁外调用同步。不要让同步与其他线程同时修改相同数据。

`sync(state_only=False)` 默认同步模型、状态及 GUI 变更，包括控制输入、扰动和选项。`state_only=True` 只同步 `mjSTATE_INTEGRATION` 对应状态并执行 `mj_forward`，通常更快，但不会拾取任意模型改动，例如代码对 `model.geom_rgba` 的修改。两种模式均处理 GUI 输入。

`update_hfield(hfieldid)`、`update_mesh(meshid)`、`update_texture(texid)` 把已修改的对应资产更新至渲染端。`close()` 和 `is_running()` 可不加锁调用；上下文管理器退出时自动关闭窗口。

`user_scn` 是用户独立维护的 `MjvScene`。可以用 `mjv_initGeom`、`mjv_connector` 添加调试几何体，再设置 `ngeom`；同步时合入最终渲染。遵守 `maxgeom` 容量，并在修改时持锁。这些可视化 geom 不增加物理碰撞体。`user_scn.flags` 也参与同步，GUI 修改的渲染标志会回写以维持一致。 [Passive viewer](https://mujoco.readthedocs.io/en/3.3.6/python.html#passive-viewer)

## 离屏渲染与 OpenGL

底层 `mjr_` 函数要求当前线程已有可用 OpenGL context。`ctx = mujoco.GLContext(max_width, max_height)` 创建辅助 context，`ctx.make_current()` 将它设为当前；一个 context 同时只能属于一个线程，后续渲染调用必须在相同线程。对象销毁时会释放，也可以显式 `ctx.free()`，释放后不再调用渲染。

更高层 `mujoco.Renderer(model, height=240, width=320)` 可用于更新场景和获取图像，其可用性取决于本机图形后端和驱动。本文的 WSLg 检查使用交互窗口，离屏渲染需另行验证。 [Rendering](https://mujoco.readthedocs.io/en/3.3.6/python.html#rendering)

## 异常与回调

原生不可恢复错误通过 `mju_error` 处理；原生自定义错误回调不能正常返回引擎继续执行。Python 绑定用 `longjmp` 跳出原生调用栈，将其转成可捕获的 `mujoco.FatalError`，并通过线程局部处理器支持并发调用。XML 或参数错误还可能产生其他 Python 异常，不能假设所有错误都属于 `FatalError`。

物理回调 `mjcb_foo` 通过 `mujoco.set_mjcb_foo(callable)` 安装，`get_mjcb_foo()` 获取经 Python 安装的回调，传 `None` 清除。getter 不应用于未经 Python 绑定安装的回调。每次进入 Python 回调都会重新获取 GIL，密集回调有明显开销；原型验证后可考虑原生插件或 C 函数指针。

以下片段在前述单关节 `model`、`data` 上执行；使用 `try/finally` 恢复原回调，避免影响后续仿真：

```python
old_callback = mujoco.get_mjcb_control()
def controller(m, d):
    d.ctrl[0] = -d.joint("hinge").qpos[0]

try:
    mujoco.set_mjcb_control(controller)
    mujoco.mj_step(model, data, nstep=10)
finally:
    mujoco.set_mjcb_control(old_callback)
```

也可用 `ctypes` 获取动态库 C 函数句柄再交给 setter；绑定直接设置原生函数指针，进入该回调不获取 GIL。回调的签名、库和对象生命周期仍必须正确。 [Callbacks](https://mujoco.readthedocs.io/en/3.3.6/python.html#callbacks)

## 批量轨迹：`mujoco.rollout`

`rollout` 把重复 `mj_step` 放入原生循环，输入初态和控制序列，返回状态轨迹及传感器数据。多个 `MjData` 可作为线程池的独立工作区，每个线程使用一个；多个模型必须具有相同整数尺寸，浮点参数可以不同。

| 输入 | 形状或条件 |
| --- | --- |
| `model` | 单个 `MjModel`，或长度 `nbatch` 的同尺寸模型序列 |
| `data` | 单个兼容 `MjData`，或长度 `nthread` 的序列 |
| `initial_state` | `(nbatch, nstate)`，`nstate=mj_stateSize(model, mjSTATE_FULLPHYSICS)` |
| `control` | `(nbatch, nstep, ncontrol)`，默认 `ncontrol=model.nu` |

通过 `control_spec` 可选择其他用户输入位标志组合。`FULLPHYSICS` 含时间、`qpos`、`qvel`、`act` 及插件状态，不是简单拼接 `qpos/qvel`。用状态 API 构造初态可避免遗漏。

下例接在第一个独立示例之后运行，使用当前状态作为两段轨迹共同的起点：

```python
from mujoco import rollout

state_spec = mujoco.mjtState.mjSTATE_FULLPHYSICS
initial = np.empty(mujoco.mj_stateSize(model, state_spec))
mujoco.mj_getState(model, data, initial, state_spec)
initial_batch = np.repeat(initial[None, :], 2, axis=0)
controls = np.zeros((2, 20, model.nu))
states, sensors = rollout.rollout(model, mujoco.MjData(model), initial_batch, controls)
assert states.shape == (2, 20, initial.size)
assert sensors.shape == (2, 20, model.nsensordata)
assert np.all(np.diff(states[:, :, 0], axis=1) > 0)
```

rollout 计算上无状态，会设置步进所需输入，原工作区 `MjData` 中已有值不影响输出。发生数值发散时，余下轨迹由当前状态和传感器值填充；时间不再递增可作为发散检测信号。

默认多个 data 的调用每次创建线程池。重复调用可用 `persistent_pool=True`，结束时调用 `rollout.shutdown_persistent_pool()`；共享持久池的该入口不是线程安全的。需要多个调用方各自管理池时使用 `with rollout.Rollout(nthread=nthread) as runner:`，在块内调用 `runner.rollout(...)`，退出自动关池；也可显式 `close()`。Python 线程能利用释放 GIL 的原生循环，但通常不如内置原生线程池高效。 [Rollout](https://mujoco.readthedocs.io/en/3.3.6/python.html#rollout)

## 优化、USD 导出与工具

`mujoco.minimize.least_squares()` 用 `mju_boxQP` 求解序列二次规划，实现非线性最小二乘。损失、Jacobian 和终止条件见同版 [least_squares notebook](https://github.com/google-deepmind/mujoco/blob/3.3.6/python/least_squares.ipynb)，不应将其当作自动适配任意目标的通用优化器。

可选 USD 导出通过 `python -m pip install "mujoco[usd]==3.3.6"` 安装依赖 `usd-core`、`pillow`。`from mujoco.usd import exporter` 后创建 `exporter.USDExporter(model=model)`。`update_scene(data=data)` 记录当前 geom、灯和相机位姿并递增帧计数；物理可以推进多步后再记录一帧，未调用更新的中间状态不会保存。`save_scene(filetype="usd")` 输出 `.usd`，也支持 `usda`、`usdc`。

构造参数还包括 `max_geom`、`output_directory`、`output_directory_root`、`light_intensity`、`camera_names`、`verbose`。输出包含 `assets/` 纹理等资源与 `frames/` 场景文件，资产引用采用相对路径，搬运时保留整个目录。`add_light(pos, intensity, radius, color, obj_name, light_type)` 和 `add_camera(pos, rotation_xyz, obj_name)` 可增加灯与相机。不同外部渲染器的光强尺度可能不同；3.3.6 文档仍将其他纹理通道、Isaac 在线渲染及自定义相机扩展列为待办，不把当前接口推断为完整支持任意渲染工作流。 [USD exporter](https://mujoco.readthedocs.io/en/3.3.6/python.html#usd-exporter)

`msh2obj.py` 用于将已弃用的 legacy MuJoCo `.msh` 表面网格转换为 OBJ；它与同样使用 `.msh` 扩展名、可包含体网格的 Gmsh 格式不同。 [3.3.6 工具源](https://github.com/google-deepmind/mujoco/blob/3.3.6/python/mujoco/msh2obj.py)

## 从源码构建

仅修改绑定或预编译轮子不适用时需要源码构建。固定 `3.3.6` 标签，准备 CMake、C++17 编译器及匹配的 MuJoCo 库；在仓库 `python/` 下创建虚拟环境，执行 `bash make_sdist.sh`，它会生成绑定需要的头文件并收集跨目录文件。随后在 `dist/` 用 `MUJOCO_PATH` 和 `MUJOCO_PLUGIN_PATH` 指向已安装库与插件目录，安装生成的 `mujoco-3.3.6.tar.gz`。macOS 的库与插件可从官方 DMG 提取。不要直接把不完整的 `python/` 子目录当作独立源码包构建。最后离开源码目录验证 `import mujoco`，避免本地同名文件遮蔽安装包。 [Building from source](https://mujoco.readthedocs.io/en/3.3.6/python.html#building-from-source)

## 从 `mujoco-py` 迁移

| 旧用法 | 原生绑定 |
| --- | --- |
| `MjSim(model)` | 自行保存 `MjModel` 和 `MjData(model)` |
| `sim.reset()` | `mj_resetData(model, data)` |
| `sim.forward()` | `mj_forward(model, data)` |
| `sim.step()` | `mj_step(model, data)` |
| `*_name2id(name)` | 命名访问器，或 `mj_name2id` |
| `get_state` / `set_state` | 明确选择 `mjtState`，使用 `mj_getState` / `mj_setState` |
| `get_joint_qvel_addr` | `jnt_dofadr` 与关节类型，或 `data.joint(name).qvel` |
| `sim.save(...)` | XML/MJB 保存 API 或 `MjSpec.to_xml()`，状态另存 |

3.3.6 源文迁移段有将 qvel 地址写成 `jnt_qposadr` 的旧表述；本章按实际数组契约修正为 `jnt_dofadr`。原生保存不会自动把当前 `MjData` 位姿转换为新增 keyframe。若需要精确续跑，明确保存足够的状态和控制输入；仅保存 `qpos/qvel` 不一定足够。

## 本章验证范围

本阶段在现有 WSL MuJoCo 3.3.6 上实跑独立摆模型、内存 include、命名访问、分步 PD 控制、传感器一致性、控制回调恢复、状态 API 和双轨迹 rollout。原样运行本章 10 秒 WSLg 示例，完成启动、步进、同步和自动退出，仿真时间约 7.268 秒。键盘和鼠标交互、实时节拍、离屏渲染、USD 可选依赖及源码构建未单独验证。
