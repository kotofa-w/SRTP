# MuJoCo / LeKiwi 自动化接口选型

当前优先用官方Python API、项目CLI和官方Skill，不以鼠标操作承担物理控制。GUI用于观察场景及核对输入；已验证的控制、推物、数据与训练均通过程序执行。

| 来源 | 真实接口与范围 | 当前建议与验证边界 |
| --- | --- | --- |
| 官方 [MuJoCo Python](https://mujoco.readthedocs.io/en/3.3.6/python.html) | `MjModel/MjData`、`mj_step/mj_forward`、actuator控制、物理接触与渲染；`python -m mujoco.viewer --mjcf=...`主要用于查看 | **首选**。现有`Simulation`已真实完成底盘、臂和接触推物；无需新增服务 |
| 官方 [MuJoCo Agent Skills](https://github.com/google-deepmind/mujoco/tree/main/doc/skills) | `mujoco-python`指导仿真、状态/控制和诊断；`mujoco-rendering`指导离屏图像 | skills.sh搜索已发现，未安装。它们是指南，不会自动增加MCP工具；main版包含较新API，须按当前3.3.6核对 |
| 项目上游 [Ekumen-OS/lekiwi](https://github.com/Ekumen-OS/lekiwi) | `standalone_mujoco_sim`、`lekiwi_sim_host`、`lekiwi_teleoperate`；后两者通过ZMQ与LeRobot客户端通信 | 当前仓库原版host已读写、底盘响应通过；短时肩响应不足，放大dt复验发散，未宣称完整通过。上游`stop_base()`仍TODO |
| 本地 `srtp_lekiwi.bridge` | 复用现有Simulation，绑定127.0.0.1:15555/15556，官方`LeKiwiClient(cameras={})`直接读写flat九维协议，1秒watchdog实际停轮 | **已实测通过的适配**：肩10.01509°、底盘约0.026763m/s，超时停轮并保留臂目标，退出后释放端口；无相机、无外部MCP |
| 社区 [Rongxuan-Zhou/mujoco-mcp-server](https://github.com/Rongxuan-Zhou/mujoco-mcp-server) | CLI `mujoco-mcp`；`sim_load/sim_step/sim_get_state/analyze_contacts`。源码实际写`data.ctrl`、执行`mj_step`、调用`mj_contactForce`，不是仅3D查看 | 可选通用MCP，未安装/未本机验收。Python≥3.10，新增mcp≥1.26、SciPy、pandas等；最后推送2026-03-05。它创建自己的仿真实例，需适配LeKiwi轮速/单位，不能自动接管现有Simulation |
| 社区 [IliaLarchenko/robot_MCP](https://github.com/IliaLarchenko/robot_MCP) | `mcp run mcp_robot_server.py`；`get_robot_state/move_robot/control_gripper`。README明确LeKiwi只支持手臂、移动底盘TBD | **不适合替换当前控制链**。最后推送2025-08-12，requirements追Git版LeRobot，涉及相机/硬件与归一化标定；README承认版本更新破坏兼容，不能与当前0.4.0环境混装 |

社区候选均经过GitHub源码核对，尚无当前工程的运行证据。搜索未找到成熟且直接覆盖“当前LeRobot0.4.0＋LeKiwi底盘＋手臂＋现有仿真实例”的专用MCP。Qoder市场工具当前不可用；不据此称未找到任何Skill，skills.sh已找到官方MuJoCo条目，也未安装未经选择的Skill/MCP。

项目常用入口为`run-lekiwi.sh check/viewer/teleop/push/collect/dataset/train/evaluate`；桥接使用`run-lekiwi.sh host`，路由到独立的`python -m srtp_lekiwi.bridge`。离线评价的 Python 接口为 `srtp_lekiwi.evaluation.evaluate(npz_path, output_json, target_distance=.05, lateral_tolerance=.02)`（后两项为关键字参数），契约见 [EVALUATION.md](EVALUATION.md)。官方Skill、MCP与项目CLI是不同层次：Skill提供操作约束，MCP暴露工具协议，CLI/Python直接执行当前模型；已存在可靠执行路径时无需为获得MCP名称另换物理实现。

数据继续保存在本地。原版`lekiwi_lerobot_record`默认上传Hub，不作为本项目本地录制入口；也不需要为验证社区工具启动模型云调用。
