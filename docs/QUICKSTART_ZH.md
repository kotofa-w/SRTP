# LeKiwi 仿真实验台图解：从推一次方块到检验模型

适用于含末端模块化的 Windows 原生实验台。Windows 负责画面和输入，WSL 中的 MuJoCo 负责物理仿真。**80 mm 是方块边长，推物目标是向前 50 mm；30 mm 是另一个夹持场景。** 先用夹爪跑通流程，再用同样的方法单独采推板。

> 下图为 Windows 原生界面上的仿真示例。图中的演示回合由程序注入键盘命令录制，仅用于说明界面操作，不能当作真人示范、实体机器人测试或策略成功率。手机上可点开截图放大查看按钮。

## 1. 启动：先确认当前场景和末端

已有可用环境可直接启动。新装先确保 Windows 有 Python 3.13，并已安装 WSL2 Ubuntu 24.04。分别在 WSL 和 PowerShell 打开**同一个仓库根目录**，不要复制别人电脑上的盘符或用户名。

<details>
<summary>首次配置命令</summary>

WSL 的 Ubuntu Bash：

```bash
bash scripts/setup-lekiwi.sh
mkdir -p "${SRTP_LEKIWI_ROOT:-$HOME/projects/srtp-lekiwi}/runs"
```

Windows PowerShell：

```powershell
py -3.13 -m venv .\work\desktop\.venv
.\work\desktop\.venv\Scripts\python.exe -m pip install mujoco==3.3.6 PySide6-Essentials==6.12.1 psutil==7.2.2
```

只做点动、录像和原生俯视回看不必先装 CUDA。要导出 LeRobot 数据集或训练，再按[学习依赖安装说明](ENVIRONMENT.md#安装复现与代理)配置 WSL。注意把其中的示例路径换成你的项目路径。

</details>

- **夹爪推物或夹持：**双击 [启动SRTP实验台.cmd](../scripts/启动SRTP实验台.cmd)。原生端初次打开为推物 80 mm，默认末端为夹爪。若当前显示夹持 30 mm，先切回推物。
- **推板推物：**先退出实验台，在仓库根目录打开 PowerShell 运行：

  ```powershell
  .\scripts\启动SRTP实验台.cmd --push-tool plate
  ```

进入左侧「采集」，点「打开单窗仿真」。观察顶部场景标签：**推物 80 mm** 随启动命令选择夹爪或刚性推板。切换到「夹持 30 mm」始终使用夹爪，切回推物恢复此次启动所选的末端。推板不能开合。要换回夹爪推物，退出后双击默认启动脚本即可。

![Windows 原生采集页：夹爪推物场景，右侧可打开单窗仿真](images/native-claw-capture.png)

*图 1　夹爪推物的准备画面。右侧是「打开单窗仿真」；打开后「取得控制」只试操作，「开始录制并控制」才记录数据。*

![Windows 原生采集页：推物 80 mm 的末端标签标明刚性推板](images/native-plate-capture.png)

*图 2　推板推物的准备画面。核对顶部的末端标签；打开后推板的夹爪开合指令不会生效。*

![MuJoCo 仿真视口：LeKiwi 的刚性推板位于机械臂末端，朝向目标方块](images/native-plate-viewport.png)

*图 3　独立截取的 MuJoCo 仿真视口。白色腕部与红色方块之间的蓝色薄片是推板，不是实体照片。*

## 2. 采集：先试操作，再录三段

1. 等画面更新，点「取得控制」。**W/S** 前后、**A/D** 横移、**Q/E** 转向，按 **Shift** 微调；先看「键位图」再动机械臂。按空格或 Esc 停轮并撤控；中键拖动视角、滚轮缩放、Home 复位。用 Xbox 手柄时先回中，再按住 LB 使能；B 停轮并撤控。
2. 若要每次从同一姿态录制，先摆好机器人和方块、松键等稳定，点「保存起点」命名。选中后点「从起点录制并控制」。如果不需要自定义起点，直接「开始录制并控制」。**夹爪、推板、夹持分别保存起点**；「从当前位置续录」不重置起点。
3. 朝方块中心对正，低速接触并沿世界 +X 推进，松键等停稳后点「结束并保存」。看到回合编号和帧数再录下一段。需要中断时用「暂停录制」，继续的是同一回合；继续或预览重连后，要等画面恢复再手动取控。

![Windows 原生采集页的录制侧栏：结束并保存、暂停录制、停轮与控制提示](images/native-recording-controls.png)

*图 4　录制中的侧栏。用「结束并保存」等待回执；「暂停录制」不会结束当前回合。*

第一次只需开仿真、短点动、保存，再按下一节回看一段；试操作标为「排除」。流程跑通后再录 3–5 段有效示范。不要把误触、卡顿或脚本输入纳入训练选集，也不要让两个实验台同时取控。详见[录制起点与故障恢复](../HANDOVER.md#保存并复用录制起点)。

## 3. 审核与导出：只把同一末端的有效回合放进选集

「关闭仿真」后进入「审核与导出」，选刚才的采集会话，点击回合右边的「回看」。用逐帧进度条检查物体前移、横偏、关节读数和动作是否符合预期。好回合标「保留」，误操作和失败回合标「排除」；拿不准就保留「待审核」，排除不会删掉原始轨迹。

![Windows 原生审核页：回合列表、俯视轨迹与逐帧播放](images/native-trial-review.png)

*图 5　审核。图中为演示导出按钮临时将回合标为「保留」，它不是合格推物样本，不应纳入训练。回放不重新运算物理，也不能证明持续接触。*

点击「导出全部保留」，或在「自定义选集」中勾选要用的回合，再导出。**不同末端或不同规格的推板不能合并**。导出保留源轨迹哈希和回合边界，生成本地 LeRobot v3 数据；原始 `trajectory.npz` 与同名 JSON 仍保留。

## 4. 评价与训练：用报告检查数据，再拿模型跑仿真

在「全部导出记录」对刚生成的选集点「评价并训练」，也可在「实验与结果」选中记录后点「只评价」。原生界面的训练按钮走项目现有 GPU 训练流程；没有配置 CUDA 时可用下节脚本的 CPU 入口进行流程复测。

![Windows 原生实验页：实验记录、运行按钮和状态与结果区域](images/native-training.png)

*图 6　实验页。左侧选记录和运行，右侧核对末端。截图只展示已选试采记录，尚未运行评价或训练；运行后右侧才显示对应结果。*

- **离线评价看轨迹。** 默认验收参考是前进至少 50 mm、最大绝对横偏不超过 20 mm。这不等于推后停稳或推动全程接触。
- **训练看链路。** 完成后查数据回读、`training_metrics.json` 和 `bc_model.pt`。多段数据按完整回合划分训练和验证；只有一段时没有验证集。模型可重载、误差下降或平面达标，都不能证明策略闭环成功。

## 5. 闭环：用刚训练的检查点验证接触与停车

![命令行闭环：训练权重进入反馈仿真，分别读取轨迹和物理报告](images/rollout-flow.svg)

打开 WSL Bash，在仓库根目录运行。在「实验与结果」点「打开产物目录」，查找该次训练生成的 `bc_model.pt`。将其 **WSL Linux 路径**填入第一行；`mktemp` 每次生成新的工作目录。这里不手工指定末端，检查点会恢复训练时使用的工具。

```bash
model="/实际的WSL路径/bc_model.pt"
mkdir -p "$HOME/projects/srtp-lekiwi/runs"
check_dir=$(mktemp -d "$HOME/projects/srtp-lekiwi/runs/quickstart-XXXXXXXX")
bash scripts/run-lekiwi.sh rollout --checkpoint "$model" --output "$check_dir/rollout"
```

打开 `$check_dir/rollout/rollout.json`，看 `auto_stop.task_passed`、`physics.hand_contact_steps` 和 `physics.nonhand_robot_contact_steps`。其中 `hand_contact_steps` 是沿用的字段名，推板模式统计推板接触步数。默认会自动停车；用的是闭环仿真，不是对原轨迹按下播放。对停稳、超调或接触有疑问时，按[评价协议](EVALUATION.md#固定初态-bc-闭环)找对应字段。正式评估需要独立初态集，此处只完成一次固定初态检查。

**不想先录制？** 按[末端模块化复现](END_EFFECTORS.md#复跑两种末端)运行 `scripts/check-lekiwi-tools.py --output <新目录> --device cpu`，可从脚本采集一直跑到两种工具分别训练、重载和闭环。CPU 复测同样需要在运行所用的 Python 环境备好 PyTorch、LeRobot 和 Rerun；基础安装只提供物理层。脚本数据仅用于验证流程，并非真人数据。推板非默认的宽、高、厚、质量和摩擦也从[同一页的命令行入口](END_EFFECTORS.md#复跑两种末端)配置。旧 164 段模型、停车卸力和依赖卸力的滤波仍是夹爪实验，请勿直接套给推板。

### 其他已经实现的入口

| 你要做什么 | 使用方式 |
| --- | --- |
| 查看夹持 | 「采集」切到「夹持 30 mm」，先对准，再按键位图合爪、抬臂。仓库的[既有夹持仿真截图](../evidence/lekiwi/desktop-grasp.png)只展示预对齐夹取，不代表能自主找目标。 |
| 使用网页版 V28 | 退出原生端后双击 [启动SRTP网页版.cmd](../scripts/启动SRTP网页版.cmd)。默认显示 30 mm 夹持，切到 80 mm 推物也仍用夹爪；可用 Rerun 3D 预览和回看；只关浏览器标签不会结束后台服务。[网页操作与恢复](DEVELOPMENT.md#网页版-v28) |
| 独立窗口试采 | 「实验与结果」→「高级操作」→「独立窗口试采（WSLg）」；在终端操作，按 Q 保存。它与原生单窗是不同入口。[终端操作及保存说明](DEVELOPMENT.md#人工推物试采入口) |
| 查数据和实验边界 | [接手说明](../HANDOVER.md) · [当前状态](../02_STATUS.md) · [第一阶段仿真证据](../evidence/lekiwi/tool-stage1-cloud-20261216.json) |
