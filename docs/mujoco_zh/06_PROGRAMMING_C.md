# C/C++ 编程与内存契约

本文依据 MuJoCo **3.3.6** 的 Programming、Simulation、公开头文件与同版引擎源码译编，覆盖 C/C++ 接入、运行时对象、状态和工作内存、动力学调用、并行与诊断。它是编程指南，不替代逐函数 API Reference；编辑模型的 `mjSpec` 见 [程序化建模](04_MJSPEC_GUIDE.md)，引擎扩展见 [插件与柔性物体](07_PLUGINS.md)。

[官方 Programming](https://mujoco.readthedocs.io/en/3.3.6/programming/index.html) · [Simulation 源文](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/programming/simulation.rst) · [公开 API](https://github.com/google-deepmind/mujoco/blob/3.3.6/include/mujoco/mujoco.h) · [许可](LICENSE)

## 1. 库、头文件与版本

MuJoCo 通过 C ABI 暴露功能，可以从 C 和 C++ 调用。引擎、抽象可视化器、OpenGL 渲染器与 UI 框架各有职责；模型解析器和编译器将 XML/`mjSpec` 转成运行时 `mjModel`。物理步进不要求窗口或 OpenGL 上下文。

应用通常只需包含 `#include <mujoco/mujoco.h>`。它包含模型、数据、可视化、渲染、UI、插件和模型编辑的公开声明。`mjxmacro.h` 供需要遍历结构字段的高级用途单独包含。`mjtNum` 是物理计算标量类型，预编译发行版使用 `double`；不要把任意 `float*` 强转成 `mjtNum*`。

使用同版头文件和动态库，启动时检查：

```c
if (mj_version() != mjVERSION_HEADER) {
  fprintf(stderr, "MuJoCo header/library mismatch\n");
  return 1;
}
printf("%s\n", mj_versionString());
```

3.3.6 的 `mjVERSION_HEADER` 为 `336`。版本一致仍不能消除错误指针、越界或第三方插件 ABI 不匹配。Windows 需确保加载目标 `mujoco.dll`，Linux 需设置库搜索路径或 RPATH，macOS 按 framework/动态库方式链接。同进程内的插件也应针对同版库构建。

官方预编译包适合一般应用开发。修改引擎才需要完整源码构建：固定 `3.3.6` 标签，使用 CMake 与 C++17 编译器；依赖由 CMake 获取。具体构建选项见同版 [构建指南](https://github.com/google-deepmind/mujoco/blob/3.3.6/doc/programming/index.rst)。本章未重新构建完整引擎或 Windows DLL。

## 2. `mjModel` 与 `mjData` 的所有权

| 对象 | 职责 | 创建 | 释放 |
| --- | --- | --- | --- |
| `mjModel` | 已编译拓扑、尺寸、质量惯量、几何、选项和数组地址 | `mj_loadXML`、`mj_loadModel`、`mj_compile`、`mj_copyModel` | `mj_deleteModel` |
| `mjData` | 状态、输入、派生量、求解器缓存、arena/stack、插件实例数据 | `mj_makeData`、`mj_copyData` | `mj_deleteData` |
| `mjSpec` | 可编辑模型描述，不是仿真工作区 | 解析或 `mj_makeSpec` | `mj_deleteSpec` |
| `mjVFS` | 调用者管理的内存文件容器 | `mj_defaultVFS`，再添加文件 | `mj_deleteVFS` |

不能用 `malloc(sizeof(mjModel))`、栈上结构副本或 `memcpy` 建立有效模型/数据对象。结构内有许多指向内部缓冲区的指针，浅复制会使两份结构共享地址，并导致重复释放或悬空引用。`mj_copyModel(NULL, src)` 与 `mj_copyData(NULL, m, src)` 才是分配新对象的深复制入口；已有目标对象必须满足对应 API 的兼容要求。

`mjData` 专属于创建它的模型布局。把另一个模型的 `mjData` 传入函数，即使 `nq` 恰好相同，也不能认为兼容。改变模型结构、重编译或替换模型后，应按新模型重新建立数据并显式迁移所需状态。

创建失败时先检查返回值，再访问成员。`mj_loadXML` 通过调用者提供的字符缓冲区返回解析/编译错误；`mj_loadModel` 载入已编译 MJB，不能用它读取 MJCF。MJB 依赖版本和构建，不应作为长期跨版本交换格式。

销毁时先结束使用对象的线程/查看器，再释放 `mjData`，最后释放 `mjModel`。这个顺序也使插件的 `destroy` 回调在模型仍有效时执行。数组指针由拥有它的对象管理，不能单独 `free(d->qpos)`，也不能在对象销毁后继续保存或使用它们。

模型的 `const` 参数表示该次计算不应改写模型，并不表示所有字段永久不可改。`m->opt` 等运行选项可在步间调整；拓扑、数量、数组布局不可原地任意改写。质量等物理常量变化可能要求 `mj_setConst(m, d)` 重算依赖常量，具体取决于字段；大多数结构编辑应回到 `mjSpec` 重新编译。修改 mesh/texture 等可视资产还涉及渲染资源刷新，不能只改数组就假定 GPU 已同步。

C++ 可以用 `std::unique_ptr<mjModel, decltype(&mj_deleteModel)>` 与相应 `mjData` 删除器表达所有权；建立对象时仍须使用 C API，不以 C++ `new` 替代。

## 3. 内存布局、数组与临时工作区

运行时数据采用连续数组与整数索引，避免逐元素对象查找。数组布局由头文件字段注释给出，通常使用 row-major；例如刚体世界位置 `d->xpos[3*body_id + k]`，世界旋转矩阵 `d->xmat[9*body_id + k]`。缓冲区内字段有对齐填充，不应假设相邻字段首尾连续。

| 字段 | 长度 | 含义 |
| --- | --- | --- |
| `qpos` | `nq` | 广义位置；free/ball joint 包含四元数 |
| `qvel`、`qacc` | `nv` | 切空间速度、加速度 |
| `act`、`act_dot` | `na` | 执行器激活状态与导数 |
| `ctrl` | `nu` | 执行器输入 |
| `qfrc_applied` | `nv` | 用户施加的广义力 |
| `xfrc_applied` | `nbody × 6` | 刚体外力与力矩；顺序为 force、torque |
| `sensordata` | `nsensordata` | 传感器输出 |
| `userdata` | `nuserdata` | 用户数据；语义由应用决定 |

`joint_id` 不等于状态地址。先用 `mj_name2id(m, mjOBJ_JOINT, "name")` 查找并检查 `-1`，再用 `m->jnt_qposadr[id]`、`m->jnt_dofadr[id]` 定位。free joint 占 7 个 `qpos`、6 个 `qvel`；ball joint 占 4 和 3。同理，传感器输出须用 `sensor_adr`、`sensor_dim`，不能把 sensor id 当数组偏移。

模型与数据的持久缓冲区在初始化时分配。变长接触/约束数据与临时工作区使用 `mjData` 的 arena/stack，由 `<size memory="..."/>` 配置容量；它不是自动增长的普通容器。容量不足时应依据实际警告/错误和 `maxuse_arena` 等统计调整模型配置。不要沿用旧文档中的不存在字段 `maxuse_memory`。

需要临时数值数组时可使用内部 stack：

```c
mj_markStack(d);
mjtNum* tmp = mj_stackAllocNum(d, m->nv);
mju_zero(tmp, m->nv);
/* 在当前标记范围内使用 tmp。 */
mj_freeStack(d);
```

每次标记都要匹配释放；支持嵌套，但 `tmp` 在相应 `mj_freeStack` 后失效。不能把它保存为长期缓存，也不能让两个线程同时操作同一 `mjData` 的 stack。应用自行分配的长期缓冲区由应用释放；MuJoCo 创建的对象由 MuJoCo 的删除函数释放。

## 4. 初始化、步进与结果时刻

最小文件加载程序 `fall.c`：

```c
#include <stdio.h>
#include <mujoco/mujoco.h>

int main(int argc, char** argv) {
  if (argc != 2 || mj_version() != mjVERSION_HEADER) return 1;
  char error[1024] = {0};
  mjModel* m = mj_loadXML(argv[1], NULL, error, sizeof(error));
  if (!m) { fprintf(stderr, "%s\n", error); return 2; }
  mjData* d = mj_makeData(m);
  if (!d) { mj_deleteModel(m); return 3; }
  for (int i = 0; i < 100; ++i) mj_step(m, d);
  mj_forward(m, d);  // 刷新积分后位置对应的派生量，不推进时间
  printf("version=%s time=%.3f nq=%d nv=%d\n",
         mj_versionString(), d->time, m->nq, m->nv);
  mj_deleteData(d);
  mj_deleteModel(m);
  return 0;
}
```

与之配套的 `fall.xml`：

```xml
<mujoco>
  <worldbody>
    <body pos="0 0 1">
      <freejoint/>
      <geom type="sphere" size=".1"/>
    </body>
  </worldbody>
</mujoco>
```

Linux shell 编译示例，`MJ` 指向含 `include/` 和 `libmujoco.so.3.3.6` 的目录：

```bash
gcc fall.c -I"$MJ/include" -L"$MJ" -Wl,-rpath,"$MJ" \
  -l:libmujoco.so.3.3.6 -o fall
./fall fall.xml
```

`mj_makeData` 建立初始状态，但不要假定所有派生量已经按当前状态计算。需要立即读取世界位姿时先 `mj_forward`。`mj_step` 先计算当前时刻的动力学，再积分至下一时刻；步进结束时 `qpos`/`qvel` 已前进，某些派生量仍对应积分前的计算。记录一致快照时，在最后一步后 `mj_forward` 刷新，或明确记录流水线所在阶段。

修改 `qpos`/`qvel` 后也应重新计算所需派生量。`mj_forward` 不推进时间，但会计算执行器、传感器、插件并调用相应回调；它不是没有副作用的通用“读操作”。

## 5. 控制输入与分步积分

在 `mj_step` 前设置 `ctrl` 适用于只依赖当前基本状态的控制器。`ctrl`、`qfrc_applied`、`xfrc_applied` 不会在每步自动清零；一次设置会保留，直到应用或回调改写。执行器输入受模型的传动、增益、动力学和限幅解释，不能普遍当作关节力矩。

需要新鲜接触、Jacobian 等派生量时，使用全局 `mjcb_control` 回调，或分步调用：

```c
mj_step1(m, d);
/* 根据已更新的位置/速度阶段量设置 d->ctrl。 */
mj_step2(m, d);
```

**3.3.6 源文勘误**：`simulation.rst` 仍写“分步仅支持 Euler，`mj_step2` 总是 Euler”。同版 [engine_forward.c](https://github.com/google-deepmind/mujoco/blob/3.3.6/src/engine/engine_forward.c) 实际对 `implicit`/`implicitfast` 调用 `mj_implicit`，其余分支调用 `mj_Euler`。因此 RK4 的分步调用会降为 Euler；需要 RK4 的多阶段反馈求值时，用 `mj_step` 和控制回调。`mj_step1` 也会调用已安装的 `mjcb_control`，不要误以为分步后全局回调自动失效。

## 6. 状态保存、复制和重置

动力学的基本状态为时间、`qpos`、`qvel`、`act`；可复现续算还可能依赖 warm-start、插件状态、mocap、控制、外力、`userdata` 和应用外部状态。只保存 `qpos` 不构成完整检查点。

3.3.6 提供 `mj_stateSize`、`mj_getState`、`mj_setState`，按 `mjtState` 位掩码选择字段。例如 `mjSTATE_INTEGRATION` 包括继续积分需要的引擎状态和输入：

```c
unsigned int spec = mjSTATE_INTEGRATION;
int n = mj_stateSize(m, spec);
mjtNum* state = mju_malloc((size_t)n * sizeof(mjtNum));
if (state) {
  mj_getState(m, d, state, spec);
  /* 保存数组时同时保存模型版本、布局与 spec。 */
  mj_setState(m, d, state, spec);
  mj_forward(m, d);
  mju_free(state);
}
```

这个数组不是跨模型格式，也不会包含任意外部控制器、网络连接或插件的 opaque data。插件必须能从配置和已保存状态重建其 opaque data。完整工作区复制可用 `mj_copyData`，其中插件的 `copy` 回调负责处理自己的数据。

`mj_resetData` 回到模型初态并重置状态/工作区，`mj_resetDataKeyframe` 使用指定 keyframe。重置后要重新设置期望控制和应用外部状态，并调用所需正向计算。不要以清零整个 `mjData` 替代重置。

## 7. 动力学、Jacobian 与接触

`mj_forward` 计算给定状态/输入的前向动力学；`mj_inverse` 根据状态和给定 `qacc` 计算逆动力学。`mj_forwardSkip`/`mj_inverseSkip` 可以复用已有效的前级缓存，用于有限差分等计算；只有确认被跳过阶段的输入未变化时才可用，不是通用性能开关。

`mj_jac` 与 `mj_jacBody`、`mj_jacSite` 等计算平移/转动 Jacobian，每部分大小为 `3 × nv`。它把 `qvel` 映射为空间速度，转置把空间力映射为广义力。使用前必须更新所需运动学量。四元数位形差分用 `mj_differentiatePos`，沿速度积分位形用 `mj_integratePos`；不能对 `nq` 个坐标简单执行 `qpos += dt*qvel`。

碰撞候选记录在 `d->contact[0:d->ncon]`。有记录不等于该接触参与约束：检查 `efc_address` 等字段。接触力使用 `mj_contactForce(m, d, id, result6)`，输出在接触坐标系中，顺序为三维 force、三维 torque。接触坐标系的法线是 `contact.frame` 的第一行；摩擦金字塔的原始 `efc_force` 分量不是普通笛卡尔力，不能直接拿前三项当 XYZ。

坐标约定依字段而异。模型中的 `body_pos`、`geom_pos` 等通常是局部量，数据中的 `xpos`、`geom_xpos` 等是世界量。内部 `cvel`/`cacc` 等空间向量采用角量在前、线量在后的表达；`mj_objectVelocity`、`mj_objectAcceleration` 的六维输出也应遵守其 API 的 rot:lin 顺序。`xfrc_applied` 与 `mj_contactForce` 则是 force:torque。**不能据六维数组长度推断分量顺序**；同版 Simulation 最后一段将 `mj_objectVelocity` 说成 translation-first，与公开头文件的 rot:lin 声明冲突，应以声明/实现为准。

## 8. 并行、回调与错误

常用并行模式是共享一份只读 `mjModel`，每个线程拥有独立 `mjData`、控制状态与输出缓冲区。不能同时步进同一 `mjData`，也不能一边步进一边无锁修改共享模型。`mjcb_control` 等函数指针是进程全局设置，安装/卸载不是线程局部操作；回调内部不能用未隔离的可变全局状态。插件实例可隔离每份 `mjData` 的状态，但插件实现仍要自行遵守线程安全契约。

MuJoCo 3.x 另有 ThreadPool/Task 接口支持引擎内部任务；它与应用建立多个独立 rollout 不是同一层并行。未测量实际瓶颈前，不应为小模型开启多层线程池。本章未测试 ThreadPool、GPU 或跨进程共享内存。

`mju_error` 是不可恢复错误路径，默认终止进程；安装 `mju_user_error` 后回调也不能正常返回到已失败的引擎调用。不要在 C 栈中任意抛 C++ 异常作为通用恢复方式。`mju_warning` 默认记录/报告警告并返回。`mju_user_malloc`/`mju_user_free` 可替换内存分配，必须成对并满足库的对齐/生命周期要求；普通应用无需更换。

运行检查主要看 `d->warning` 的次数/信息、`solver_niter`、求解器统计、`maxuse_arena` 和能量等。计时统计需安装 `mjcb_time`，否则 duration 为零。数值异常可能使引擎自动重置状态；因此“程序未崩溃”不等于轨迹有效，应同时检查时间连续、状态有限与警告。

## 9. 本轮验证与边界

2026-11-18，WSL Ubuntu 24.04 的现有 MuJoCo 3.3.6 wheel（公开 C 头文件、`libmujoco.so.3.3.6`）与 GCC 实测：本节 `fall.c`/XML 的文件加载及 100 步循环，和下一章的动态 `.so` 传感器、`mem:` 资源提供器联合运行。默认步长 0.002 s，联合例输出 `time=0.200`、球心高度 `0.80183800`、传感器 `42.0`、`nplugin=1`。均正常释放并退出。

首次编译经 PowerShell 传 Bash 的变量路径丢失，报头文件找不到；改为明确路径后通过。这是调用命令问题，不是引擎编译故障。示例证明 Linux C ABI 与最小生命周期可运行；未验证 Windows/MSVC、macOS、所有底层 API、并行及错误恢复，也不表示模型材料或实际任务已校准。

