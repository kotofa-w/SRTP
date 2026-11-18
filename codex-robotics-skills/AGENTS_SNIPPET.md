# 机器人仿真与控制规则片段 (针对 Codex / AGENTS.md)
# 可直接追加到 ~/.codex/AGENTS.md 或项目根目录 AGENTS.md

## 机器人仿真与控制原则 (Robotics Guidelines)

1. **真实物理度量 (Done Means Measured)**:
   - 评测机械臂抓取、推物或移动底盘导航是否成功，必须以机器人释放动作后、物理场景稳定静止 (Settled) 时的物理传感器测量值（如最终坐标 `xpos`、位移距离、接触物理步数）为准，不得仅凭指令已下发或打印日志宣称完成。
   - 严禁在仿真初始化完成后直接改写 `qpos` 伪造位移，所有动作必须由轮速或关节执行器 (Actuators) 产生。

2. **MuJoCo Python 开发规范**:
   - 严禁使用过时的 `dm_control` 模式或通过整数索引访问模型。务必使用现代命名访问（如 `data.body('name').xpos`, `model.geom('name').id`）或 `mujoco.bind`。
   - 优先通过 `MjSpec` 过程化构建和组装模型；动态修改场景参数时复用 `spec.recompile(m, d)`。

3. **交互调试与 3D 观察**:
   - 使用 `mujoco-studio-web` 技能启动实时 3D 仿真服务时，通过控制台输出的 WebViewer 链接直接在浏览器（如 Chrome / Edge）中观察。
   - 利用 `viewer_plugin.py` 的 Dear ImGui 面板调试模型参数，利用实时热重载 (Hot-Reload) 边调边看。

4. **语言与术语保留**:
   - 解释说明、步骤阐述与用户沟通全部使用中文；
   - 核心物理和代码术语（如 `MuJoCo`, `Simulation`, `qpos`, `qvel`, `Actuator`, `Hot-Reload`, `MjModel`, `MjData`, `Bake`, `Step` 等）保持英文。
