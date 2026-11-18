# 插件、资源提供器与柔性物体

本文按 MuJoCo **3.3.6** 的 Extensions、公开 `mjplugin.h`、第一方 elasticity 插件与 Modeling 译编。覆盖插件使用/开发契约、动态库注册、资源提供器，以及线缆和布料的当前建模路线；官方插件开发章节本身尚不完整，因此本文把补充说明与本地实测边界明确列出。

[官方 Extensions](https://mujoco.readthedocs.io/en/3.3.6/programming/extension.html) · [固定源文](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/programming/extension.rst) · [接口头文件](https://github.com/google-deepmind/mujoco/blob/3.3.6/include/mujoco/mjplugin.h) · [第一方插件](https://github.com/google-deepmind/mujoco/tree/3.3.6/plugin) · [许可](LICENSE)

## 1. 两种扩展解决不同问题

引擎插件把用户逻辑接入动力学/传感器计算流水线；资源提供器扩展模型和资产的读取来源。它们都经注册表使用，但不共享实例状态机制。

| 机制 | 注册对象 | 主要用途 |
| --- | --- | --- |
| Engine plugin | `mjpPlugin` | 自定义执行器、传感器、被动力、SDF |
| Resource provider | `mjpResourceProvider` | 从 URI 指定的内存、包、网络或其他来源读 XML、mesh、texture |
| 全局物理回调 | `mjcb_*` | 原型控制与应用特定计算，生命周期和共享状态由应用管理 |
| `mjVFS` | 调用者持有的内存文件容器 | 在模型加载时提供内存文件，适合已有资产字节 |

插件让模型把扩展依赖写进 MJCF，不必把全部物理逻辑藏在应用回调里。2.3.0 引入的这一机制支持实例隔离、状态序列化与多个插件共存；这些优势要求开发者遵守接口，不能让插件代码使用无保护的可变全局状态。

资源提供器也不会自动实现 HTTP、身份认证、压缩包读取或缓存。注册 `http` scheme 只意味着由对应回调处理该 URI；这些传输能力仍需实现。本文的资源例全部离线。

## 2. 插件代码与插件实例

**插件**是函数与静态描述的集合，存放于 `mjpPlugin` 并注册一次，名字应全局唯一。代码应根据传入模型、数据和 instance id 工作。

**插件实例**是模型元素，类型为 `mjOBJ_PLUGIN`，数量为 `m->nplugin`，可用 `mj_name2id`/`mj_id2name` 查找。相同插件可有多个实例，一个实例也可服务多个元素。例如电机的执行器和温度传感器可以共用状态；多个电机的神经网络输出也可由一个实例批量计算。

这不是“每个线程自动复制任意 C++ 对象”。同一模型对应的每份 `mjData` 有自己的实例状态/数据；插件代码和注册表仍是进程共享的。

### 能力位

`capabilityflags` 是位掩码，可组合多个能力：

| 标识符 | 用途 |
| --- | --- |
| `mjPLUGIN_ACTUATOR` | 执行器输出 |
| `mjPLUGIN_SENSOR` | 传感器测量 |
| `mjPLUGIN_PASSIVE` | 被动力 |
| `mjPLUGIN_SDF` | Signed Distance Field 几何 |

`needstage` 声明传感器需要的位置、速度或加速度计算阶段。`compute` 收到当前 `capability_bit`；多能力插件须按该调用类别写对应输出，不能假定每步只调用一次。

## 3. MJCF 声明与配置

先在 `<extension>` 声明插件依赖，再在元素处引用。插件必须在解析/编译前注册；仅写 XML 不会自动搜索和下载同名动态库。

```xml
<extension>
  <plugin plugin="example.motor_sensor">
    <instance name="motor_shared">
      <config key="resistance" value="1.0"/>
    </instance>
  </plugin>
</extension>
```

上例仅演示结构，`example.motor_sensor` 是占位名称，不是 MuJoCo 内置可运行插件。对应的 `<actuator><plugin instance="motor_shared"/></actuator>` 和 `<sensor><plugin instance="motor_shared"/></sensor>` 引用同一实例。

若只供单个元素使用，可在元素上指定 `plugin="..."` 隐式创建实例，并把 `<config>` 放在该处。显式实例引用 `instance="..."` 不能同时在引用处重新配置；配置属于实例创建位置。有效 key 由插件的 `attributes` 声明，参数字符串的具体含义、范围和解析由实现负责，不是所有值都能由通用编译器判定。

## 4. 时间状态与 opaque data

| 类别 | 存储 | 谁负责 | 是否随引擎状态保存 |
| --- | --- | --- | --- |
| Plugin state | `d->plugin_state` 的 `mjtNum` 数组；地址见 `m->plugin_stateadr` | 引擎分配，插件更新 | 可纳入 `mjSTATE_PLUGIN` 等状态掩码 |
| Plugin data | `d->plugin_data[instance]` 中的 opaque 地址值 | 插件 `init` 分配，`destroy` 释放，`copy` 正确复制 | 不作为任意对象序列化 |
| 配置 | 模型中的字符串属性 | 编译后按实例读取 | 随模型描述存在 |

`nstate` 返回每实例所需的 `mjtNum` 数量，可以依赖模型配置。它不是 C++ 对象字节数。将温度、滞后等影响动力学的时间变量只藏在 opaque data 中，会使状态恢复失真。

opaque data 可保存网络权重、预计算矩阵等内部结构，但必须能由配置、插件状态和 MuJoCo 状态重建。`mj_copyData` 会复制数值插件状态，并调用插件 `copy` 处理数据；若保存堆指针，不可把地址原样复制后让两个实例共同释放。

有状态执行器也可通过 `actuator_act_dot` 使用 `d->act`/`act_dot`，由引擎积分；`advance` 在激活积分后调用，必要时可覆写激活值。用户指定的 `dyntype` 状态放在插件激活状态之后。是否支持有限差分和精确续算仍取决于插件是否遵守上述契约。

### 主要生命周期回调

- `nstate`、`init`、`reset`、`compute` 为基础必需入口，`init` 成功返回 `0`，失败返回 `-1`。
- 传感器插件提供 `nsensordata`，为各传感器声明输出维数。
- 持有资源时提供 `destroy`；需要复制内部数据时提供 `copy`。
- `advance` 处理随时间推进的操作；不能假定每次 `compute` 都应增加时间状态，因为一次积分可能重复计算动力学。
- `visualize` 可向抽象场景添加显示内容。SDF 另有专门方法。

先用 `mjp_defaultPlugin` 初始化整个结构，再填写所需字段，可以避免未初始化函数指针。实际签名以本章链接的 3.3.6 头文件为准。

## 5. 注册与动态加载：可运行的最小传感器

一次性插件可以静态链接后调用 `mjp_registerPlugin`。可复用插件通常打包为 `.so`、`.dll` 或 `.dylib`，在动态库加载时完成注册。`mjPLUGIN_LIB_INIT` 对编译器展开成合适的初始化入口；用户通过 `mj_loadPluginLibrary` 加载，比自己直接调用 `dlopen`/`LoadLibrary` 更符合 MuJoCo 契约。`mj_loadAllPluginLibraries` 用于扫描专用目录；不要假设所有宿主程序都会自动扫描同一目录。

下面 `constant.c` 输出常量 42，无时间状态、无堆资源，因此无需 `destroy` 或 `copy`。它仅演示动态注册、尺寸声明与按实例写传感器数组，不是物理传感器模型。

```c
#include <mujoco/mujoco.h>

static int ns(const mjModel* m, int i) { return 0; }
static int dim(const mjModel* m, int i, int s) { return 1; }
static int init(const mjModel* m, mjData* d, int i) { return 0; }
static void reset(const mjModel* m, mjtNum* s, void* p, int i) {}
static void compute(const mjModel* m, mjData* d, int i, int cap) {
  for (int s = 0; s < m->nsensor; ++s) {
    if (m->sensor_plugin[s] == i)
      d->sensordata[m->sensor_adr[s]] = 42;
  }
}

mjPLUGIN_LIB_INIT {
  mjpPlugin p;
  mjp_defaultPlugin(&p);
  p.name = "srtp.constant_sensor";
  p.capabilityflags = mjPLUGIN_SENSOR;
  p.needstage = mjSTAGE_POS;
  p.nstate = ns;
  p.nsensordata = dim;
  p.init = init;
  p.reset = reset;
  p.compute = compute;
  mjp_registerPlugin(&p);
}
```

下面的宿主 `demo.c` 同时演示动态插件和资源提供器，加载的 MJCF 只有一个自由下落球和上述传感器。将两份 C 文件放在同一目录。

```c
#include <stdio.h>
#include <string.h>
#include <mujoco/mujoco.h>

static const char xml[] =
  "<mujoco><extension><plugin plugin='srtp.constant_sensor'/></extension>"
  "<worldbody><body pos='0 0 1'><freejoint/>"
  "<geom type='sphere' size='.1'/></body></worldbody>"
  "<sensor><plugin plugin='srtp.constant_sensor'/></sensor></mujoco>";

static int open_resource(mjResource* r) {
  return strcmp(r->name, "mem:demo.xml") == 0;
}
static int read_resource(mjResource* r, const void** buffer) {
  *buffer = xml;  // 静态存储，在资源关闭前一直有效
  return (int)strlen(xml);
}
static void close_resource(mjResource* r) {}  // 本例没有分配资源

int main(int argc, char** argv) {
  if (mj_version() != mjVERSION_HEADER || argc != 2) return 1;
  mj_loadPluginLibrary(argv[1]);  // 必须早于 XML 编译
  mjpResourceProvider p;
  mjp_defaultResourceProvider(&p);
  p.prefix = "mem";
  p.open = open_resource;
  p.read = read_resource;
  p.close = close_resource;
  if (mjp_registerResourceProvider(&p) <= 0) return 2;
  char error[1024] = {0};
  mjModel* m = mj_loadXML("mem:demo.xml", NULL, error, sizeof(error));
  if (!m) { fprintf(stderr, "%s\n", error); return 3; }
  mjData* d = mj_makeData(m);
  if (!d) { mj_deleteModel(m); return 4; }
  for (int i = 0; i < 100; ++i) mj_step(m, d);
  mj_forward(m, d);
  printf("version=%s time=%.3f z=%.8f sensor=%.1f nplugin=%d\n",
         mj_versionString(), d->time, d->qpos[2],
         d->sensordata[0], m->nplugin);
  int ok = d->time > 0 && d->qpos[2] < 1 && d->sensordata[0] == 42;
  mj_deleteData(d);
  mj_deleteModel(m);
  return !ok;
}
```

Linux shell 中，`MJ` 指向 3.3.6 库目录：

```bash
gcc -shared -fPIC constant.c -I"$MJ/include" -L"$MJ" \
  -Wl,-rpath,"$MJ" -l:libmujoco.so.3.3.6 -o constant.so
gcc demo.c -I"$MJ/include" -L"$MJ" \
  -Wl,-rpath,"$MJ" -l:libmujoco.so.3.3.6 -o demo
./demo ./constant.so
```

不要在仍有模型/数据可能调用插件时卸载动态库。插件注册、加载失败与 ABI 不匹配应在宿主启动阶段处理；本例只用模型编译错误捕获缺少插件的情况。

## 6. 资源提供器：URI 与缓冲区生命周期

`mjp_registerResourceProvider` 把描述注册到全局表，成功返回正值。资源名 `prefix:...` 选择对应 provider；scheme 不区分大小写，但 `http:` 与 `https:` 是两个不同 scheme，冒号必不可少。提供器注册后即可供加载入口使用。

`mjResource` 保存资源名、每次打开的 `data`、时间戳和 provider 引用。provider 自身还有一个 opaque `data` 指针，适合只读共享配置；它不是每个打开资源的独立缓冲区。

| 回调 | 契约 |
| --- | --- |
| `open` | 检查名称、建立资源数据，失败返回 `0`，成功返回 `1` |
| `read` | 通过 `const void**` 返回字节地址，返回长度；失败 `-1` |
| `close` | 释放该资源打开时拥有的资源 |
| `getdir` | 可选，提供资源目录与长度，用于相对资产路径 |
| `modified` | 可选，对传入时间戳比较：相同 `0`，资源较新 `>0`，较旧 `<0` |

`read` 返回的是指向字节的借用指针，不是将内容复制到引擎分配的输出缓冲区；它不能指向已返回函数的局部数组，也不能在引擎仍读取时释放。申请了堆内存就要在相应 `close` 释放；打开失败时也应处理已申请的部分资源。包含相对 `include`、纹理或 mesh 的 URI 模型需要正确实现 `getdir` 等路径语义；上例固定单文件内存 XML 没有此需求。

官方 3.3.6 Extensions 的 data URI 示例含 `base65` 拼写和未定义辅助函数，且 `open` 示例未给出完整成功返回，因此属于说明性伪代码。本文没有把它作为可运行实现复制；上节 `mem:` 例提供完整可编译的离线替代示例，不实现通用 data URI 解码。

## 7. 第一方插件与 SDF

3.3.6 仓库提供 actuator（PID）、sensor（touch grid）、elasticity（线缆）和 sdf 等插件目录。是否已编译进当前发行包、是否已加载注册，需要分别核实。Python wheel 的 `import mujoco` 会加载其附带插件，但这不保证独立 C 宿主自动发现 wheel 的插件目录。本轮线缆 Python 示例证明该环境的 cable 插件已可用；没有运行 PID、touch grid 或 SDF 示例。

SDF 插件通过局部坐标查询函数定义隐式几何：`sdf_distance` 返回有符号距离，`sdf_gradient` 返回梯度；`sdf_staticdistance`、`sdf_attribute`、`sdf_aabb` 支持编译期属性与视觉 mesh 生成。精确距离场优先，表面为零、内部为负且离表面单调增长的函数也可用于碰撞，但可能需要更多搜索起点。

SDF 碰撞在 AABB 交集内以 Halton 点为初值，最小化与两距离场有关的目标；`sdf_initpoints` 与 `sdf_iterations` 控制搜索工作量。非凸场存在局部极小值，因此增大参数不等于完备碰撞证明。渲染 mesh 与运行时距离查询也不应混为同一表示。参考 [SDF README](https://github.com/google-deepmind/mujoco/blob/3.3.6/plugin/sdf/README.md)。

## 8. 线缆：`composite` 与 elasticity.cable

3.3.6 的 cable 插件离散化近似不可伸长的一维连续体，用刚体链和关节承载弯曲/扭转。它适用于轴向拉伸相对可忽略的细杆/线缆，不是任意可伸长绳索的材料模型。`twist`、`bend` 的单位是 Pa，响应还依赖截面几何；不能把数值直接理解为单个关节弹簧的 N·m/rad。

| 配置 | 3.3.6 含义 |
| --- | --- |
| `twist` | 扭转刚度参数，Pa |
| `bend` | 弯曲刚度参数，Pa |
| `flat` | true 时以直线为无应力配置；false/未指定时采用 XML 初始形状 |
| `vmax` | 大于零时按机械应力着色，指定色标最大应力，N/m² |

自包含的 `cable.xml`：

```xml
<mujoco>
  <option timestep=".001"/>
  <extension><plugin plugin="mujoco.elasticity.cable"/></extension>
  <worldbody>
    <composite type="cable" curve="s" count="8 1 1" size=".4"
               offset="0 0 1" initial="none">
      <plugin plugin="mujoco.elasticity.cable">
        <config key="twist" value="1e6"/>
        <config key="bend" value="1e6"/>
      </plugin>
      <joint kind="main" damping=".01"/>
      <geom type="capsule" size=".005"/>
    </composite>
  </worldbody>
</mujoco>
```

`curve="s"` 定义本例的直线路径；`initial="none"` 使根端固定于其父体，后续链段在重力下运动。`composite` 是编译期生成器，运行时是生成的 body/joint/geom；它不是 `flex`。连接端点或设置执行器时，须检查生成名称与实际拓扑，不能套用另一个 count 的索引。

官方较长示例见 [cable.xml](https://github.com/google-deepmind/mujoco/blob/3.3.6/model/plugin/elasticity/cable.xml)，材料说明见 [elasticity README](https://github.com/google-deepmind/mujoco/blob/3.3.6/plugin/elasticity/README.md)。官方 Extensions 中关于二维 elasticity 插件的概述保留旧描述；在 3.3.6 建模布料时优先使用以下原生 flex 弹性接口，不能据旧概述推断存在可直接调用的 shell 插件。

## 9. 布料：二维 `flexcomp` 与原生 elasticity

旧 `composite type="cloth"` 已弃用。3.3.6 Modeling 推荐二维 `flex`；`flexcomp` 自动生成底层 flex 和承载顶点运动的 bodies/joints。`flex` 是引擎原生可变形对象，**不要求 engine plugin**。

`cloth.xml` 使用二维三角网格和弹性参数：

```xml
<mujoco>
  <option timestep=".001"/>
  <worldbody>
    <flexcomp name="cloth" type="grid" dim="2" count="4 4 1"
              spacing=".05 .05 .05" pos="0 0 1"
              radius=".002" mass=".1">
      <edge damping=".01"/>
      <elasticity young="1e4" poisson=".3" thickness=".002" elastic2d="stretch"/>
      <pin id="0 3"/>
    </flexcomp>
  </worldbody>
</mujoco>
```

`dim="2"` 指元素维数，不是把运动限制在 XY 平面；顶点仍可在三维空间运动。`pin` 按生成顶点编号固定两个顶点，编号需结合网格布局理解。`young` 为 Young's modulus，`poisson` 为 Poisson ratio，`thickness` 为二维材料厚度；`radius` 是碰撞/显示相关几何半径，不能当作同义厚度。`mass` 在该生成器上指定总质量。`edge damping` 为本例补充耗散，不能替代材料弹性。

`flex` 可以有 1/2/3 维元素，原生弹性、边约束、接触及自碰撞的选择会影响可伸长性、弯曲行为和计算负担。本例使用 `elastic2d="stretch"`。3.3.6 会拒绝为含固定点的 flex 生成弯曲刚度，因此在此模型上用 `bend` 或 `both` 会报 `pins are not supported for bending`。织物各向异性、折皱和接触精度需要单独验证。详细属性见 [XML 字典](02_XML_REFERENCE.md) 与 [同版 Modeling](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/modeling.rst)。

两份 XML 的共用无图形检查：

```python
import mujoco
import numpy as np

for path in ("cable.xml", "cloth.xml"):
    model = mujoco.MjModel.from_xml_path(path)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    for _ in range(100):
        mujoco.mj_step(model, data)
    mujoco.mj_forward(model, data)
    assert np.isfinite(data.qpos).all()
    assert abs(data.time - 0.1) < 1e-9
    assert not data.warning.number.any()
    print(path, model.nq, model.nv, model.nplugin, model.nflex, data.time)
```

## 10. 实测结果与未覆盖范围

2026-11-18，WSL Ubuntu 24.04、Python 3.12、MuJoCo **3.3.6** 与 GCC：

| 示例 | 实际结果 | 证明范围 |
| --- | --- | --- |
| 动态 C 传感器 + `mem:` provider | `version=3.3.6 time=0.200 z=0.80183800 sensor=42.0 nplugin=1`，退出 0 | `.so` 注册、URI XML 读取、实例输出、100 步与释放 |
| Cable | `nq=24 nv=18 nplugin=1 nflex=0`，100 步、0.1 s，最大刚体坐标变化约 0.05118 m，警告全零 | 此环境 cable 插件、生成器与无图形推进可用 |
| Cloth | `nq=42 nv=42 nplugin=0 nflex=1`，100 步、0.1 s，最大顶点坐标变化约 0.04954 m，警告全零。施加同一位移后，开启与关闭拉伸弹性的被动力向量之差范数约 0.05804 | 二维原生拉伸弹性 flex 编译、推进和恢复力可用，无插件依赖 |

最初简化 cable XML 时漏写 `curve="s"`，编译报 `fromto points too close in geom`；显式路径修正后通过。因此本例保留该参数，不能把失败版当作可运行模板。测试只涉及短时重力运动，没有添加地面接触或验证材料标定；没有运行 GUI、长时稳定性、自碰撞、动态库热卸载、有状态插件复制/序列化、网络 provider 或跨平台构建。
