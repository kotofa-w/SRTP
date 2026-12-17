# 第五阶段｜从虚拟相机测方块位置和朝向

**测的是什么？** 给 80 mm 推物方块的顶面贴一个方向码，用实际渲染的 RGB 图像估计方块中心的世界坐标和偏航角。机器人仍由原脚本控制，不把视觉观测或图像处理耗时反馈给控制器。本实验不连接摄像头，也不等于已经做过实物标定。

## 在 WSL 复跑

在仓库根目录使用已配置 LeKiwi 的 Python。需有带 `cv2.aruco.ArucoDetector` 的 OpenCV（云端为 opencv-python-headless 4.11），不要并装多套共享 cv2 的包。无桌面而支持 EGL 时可执行下列命令；使用 WSLg 时可以不指定 `MUJOCO_GL`。每次请用新目录。

```bash
py="$HOME/projects/lekiwi/.venv/bin/python"
out="$HOME/projects/srtp-lekiwi/runs"
MUJOCO_GL=egl "$py" scripts/check-lekiwi-vision.py --output "$out/vision-push-01"
MUJOCO_GL=egl "$py" scripts/check-lekiwi-vision.py --source T3 --stride 6 --output "$out/vision-turn-01"
MUJOCO_GL=egl "$py" scripts/check-lekiwi-vision.py --source T5 --output "$out/vision-t5-a"
MUJOCO_GL=egl "$py" scripts/check-lekiwi-vision.py --source T5 --camera-side opposite --output "$out/vision-t5-b"
MUJOCO_GL=egl PYTHONPATH=extension "$py" -m unittest discover -s extension/tests -p 'test_vision_benchmark.py' -v
```

- `--source push`（默认）运行已有直推脚本；`T1`–`T6` 接入第四阶段的任务观察回调。默认末端是柔顺板；`--tool plate` 或 `--tool claw` 可切换。脚本成功退出只说明能产生观测，不代表控制任务达标。任务成败看 `simulation/` 留存的独立记录。单独恢复第五阶段补丁时，接入 T 系列还需要第四阶段；运行坐标交叉验证需要第三阶段。
- `--stride 6` 是每 6 个控制帧采一张，即约 5 Hz；改为 1 可以逐帧采样。**主动跳过的帧不算识别丢帧。** 直推回调在每步结束后触发，第一张为第一步之后，不能直接按下标和动作前的状态表配对。T 系列从初态开始。每次都按当时的同一份关节状态对照。
- 先看 `calibration.png`、`occluded.png`、`last.png`；再看 `summary.json`，`clean` 为不加遮挡的观测，`paired_occlusion_every_six_samples` 为每六张在同一物理状态多拍的一张局部遮挡图。未检出时 `estimate` 为 null，不沿用前一帧。误差统计只含有效估计，丢帧另计；不能把全丢的 null 当成零误差。
- `frames.jsonl` 可按 `frame`、`sim_time_s` 和 `occluded` 追查单帧。位置误差是世界平面中心距离（mm）；朝向误差按跨 ±180° 的最小角差绝对值（°）。`prepare_ms` 包含状态复制、正向计算及构图，`render_ms` 是渲染与读回，`estimate_ms` 是 RGB 到位姿，`total_ms` 是三者之和。均为主机实测时间，不含冷启动、一次性标定、仿真推进、落盘和通信。不把顺序离线采样当作摄像头实时传输，也不把每秒处理量当作传感器帧率。

## 标定、坐标与误差来源

1. **独立成像。** [渲染器](../extension/srtp_lekiwi/vision_benchmark.py)复制实际场景的 MJCF，添加固定相机和无碰撞、无质量的黑白码片。只复制关节状态到渲染副本，调用 MuJoCo 离屏渲染，不在二维图像上按真值绘制角点。为隔离基础测量误差，关闭阴影和反射。世界系单位 m，Z 向上，偏航从 +X 到 +Y 为正。
2. **标定。** 相机默认 640×480，垂直视场 44°，理想针孔、像素方形、无畸变。地面高度 −0.100 m。四块已知位置的 72 mm 参考码（ID 1–4）提供 16 个角点。[OpenCV solvePnP](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html) 求世界到相机变换，求逆得到 `T_world_camera_cv`。参考码缺失、重复、深度不合理或重投影 RMS 超过 1.5 px 时停止；不退回真实相机姿态。四块码只在首帧标定时必需。
3. **检测。** 用 [ArUco](https://docs.opencv.org/4.x/d5/dae/tutorial_aruco_detection.html) 的 DICT_4X4_50 字典识别顶面 ID 23，外边长 56 mm，印刷横轴对齐物体 +X。把四条像素射线与标称顶面（−0.100 + 0.080 + 0.0002 m，末项是码片厚度）求交，用解码后有序的四角拟合中心和方向。缺失、重复、射线无效或边长偏离超过 15% 时拒绝本帧。
4. **方块翘起时。** 纯平面结果始终另存为 `upright`。主估计同时用 [IPPE_SQUARE](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html) 从这四角求候选方向。假设最低角仍接地：中心高度是地面高度加半边长乘旋转矩阵第三行各元素绝对值之和。由此确定码心射线深度，再沿顶面法线回推方块中心。只有在估计倾角为 5° 至 30° 之间、重投影 RMS ≤ 1.5 px 且比水平解和另一可行解都至少好 0.25 px 时启用；其余保留水平解。阈值是此成像条件下的保守工程选择。看 `tilt_corrected` 次数和相同像素下 `upright_position_mm`、`position_mm` 的差别，勿用真值选择分支。
5. **只在评分时用真值。** [核查脚本](../scripts/check-lekiwi-vision.py)取同一时刻仿真方块自由关节的位置、四元数算误差。[MuJoCo 相机](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-camera)本地 X 右、Y 上、−Z 前，右乘 diag(1,−1,−1,1) 后与第三阶段的 OpenCV 约定（X 右、Y 下、Z 前）一致。真值外参仅用于独立比较。

**限制。** 只针对固定相机、平地和近似直立且接地的方块。推物时的倾斜、离地、边缘遮挡都会造成偏差或失检；遮挡试验是固定局部挡片，不是自然遮挡分布。实物还需要相机内参与畸变标定、参考码实测坐标、固定关系和时间同步，并重新验证运动模糊、光照、遮挡和延迟。


## 实测｜朝哪边放相机？

下图是同一条 T5 转弯轨迹第 564 帧的两个原始视角。左图中手腕挡住了方块顶码的边缘，右图能看到完整的码。两次相机位于世界坐标 (0.54, −0.30, 0.78) m 和 (0.54, +0.22, 0.78) m，各自用首帧重新标定。这是先发现问题再选的对照位置，不是盲测或最优机位。

| 默认机位：未识别 | 对侧机位：有效识别 |
|---|---|
| ![夹臂挡住顶码右下缘](../evidence/lekiwi/vision-actual-20261217.png) | ![换到另一侧，码片完整露出](../evidence/lekiwi/vision-opposite-20261217.png) |

以下为 [2026-12-17 云端仿真记录](../evidence/lekiwi/vision-benchmark-20261217.json)。固定 seed 0；直推夹爪和柔顺板使用 `--stride 1`，其余每六个控制帧采一张。误差为有效帧的第 95 百分位。耗时为准备、渲染、识别之和的中位数。

| 任务 / 末端 | 识别 / 取样 | 失检率 | 位置 P95 (mm) | 偏航 P95 (°) | 耗时 (ms) |
|---|---:|---:|---:|---:|---:|
| 直推 / 夹爪 | 234/234 | 0% | 2.32 | 0.71 | 115.8 |
| 直推 / 刚性板 | 39/39 | 0% | 1.09 | 0.36 | 111.3 |
| 直推 / 柔顺板 | 234/234 | 0% | 1.10 | 0.32 | 103.3 |
| T3 / 柔顺板 | 42/42 | 0% | 1.27 | 0.49 | 129.6 |
| T5 / 柔顺板，默认 | 46/95 | 51.6% | 1.29 | 0.44 | 110.6 |
| T5 / 柔顺板，对侧 | 95/95 | 0% | 0.92 | 0.58 | 112.4 |

- **识别和控制是两件事。** 两次 T5 的 568 个控制采样时刻、关节状态与动作逐项相同；仅改变观察机位。T3 的控制任务通过，T5 两次都未满足终点位置和朝向条件。两视角失检集不同，表中偏航误差不能当作同帧对比。
- **能看见不等于无偏。** 直推夹爪 74 帧采用倾角修正，其余 160 帧走水平解。相同像素的全水平基线位置 / 偏航 P95 为 8.46 mm / 2.45°。独立换位测试发现，刻意倾斜且解有歧义时，退回水平解仍可偏约 16 mm；悬空或穿地等超假设情形可达约 27 mm，且不总会拒绝。不能据此测任意三维姿态。
- **遮挡与时延。** 124 张额外遮挡图均无输出，其中 116 张的未加挡片配对图原本可识别，另 8 张原本就失检。对侧 T5 的识别中位数约 7.0 ms，渲染读回约 104.7 ms；当前云端离线流程不能保证 30 Hz 视觉闭环。遮挡图固定在配对图之后测量，不做遮挡对耗时的因果推断。
