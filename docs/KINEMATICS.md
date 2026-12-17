# LeKiwi 通用坐标、运动学与移动底盘补偿

这是 MuJoCo 研究入口，不替换现有采集、遥控、直推或模型训练默认行为。末端由当前仿真加载，原装夹爪、旧刚性板和带被动滑块的柔顺板使用同一套坐标和解算；不会把夹爪开合或柔顺滑移算进五个可控几何自由度。

## 坐标口径

齐次矩阵 T_A_B 把 B 系坐标变换到 A 系。距离为 m，几何关节角和角误差为 rad；项目原九维动作中的关节目标和底盘偏航速率仍为度和度/秒，不能直接传入弧度。矩阵工具位于 [kinematics.py](../extension/srtp_lekiwi/kinematics.py)。

~~~text
world → base → arm → wrist → mount → tcp
      ├→ object
      ├→ target    （调用方明确给定 T_world_target）
      └→ camera    （所选模型相机，随其挂载位姿更新）
~~~

- arm 是机械臂座，不是底盘中心；mount 由真实腕部位姿和工具配置的安装偏移、转角建立。TCP 仍锚定旧几何或新 MJCF site，柔顺板 TCP 随实际被动压缩移动，不用标称 320/340 mm 代替。
- Kinematics.frames() 返回同一姿态的 T_world_frame；transform(source,destination) 返回 T_destination_source。世界平面偏航从 +X 朝 +Y 为正。不存在的目标或相机不补造。
- MuJoCo 原生相机轴为右、上、后；默认输出的 OpenCV 轴为右、下、前，把相机右乘 diag(1,−1,−1,1)。两者是同一个相机，不是重新标定。front 三种末端都有；拆除夹爪后，原腕部相机不在两个推板模型里，不补造。[MuJoCo 3.3.6 相机说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-camera)

## 求解和底盘补偿

- 正运动学复制当前全状态的广义位置，在独立 MjData 内计算所需姿态；只覆盖明确提供的几何关节和底盘假设，不动仿真、不步进。FK/Jacobian/IK 参考系支持 world、base、arm；姿态图也可转换 TCP、物体、目标和相机。
- 逆运动学在五个关节与对应执行器允许区间的交集中寻优。默认只解三维位置；提供 3×3 旋转时会一起对姿态求解。五自由度通常不能任意满足六维目标，读取 converged、位置和朝向残差，不拿最后一次迭代当成功。[MuJoCo 3.3.6 Jacobian](https://mujoco.readthedocs.io/en/3.3.6/APIreference/APIfunctions.html#mj-jac)作用在实际 TCP 世界位置上，而非只在腕关节原点。
- 奇异检查报告当前任务 Jacobian 的秩、最小奇异值和距离限位不足 0.5° 的关节。朝向行用 0.10 m/rad 量纲缩放，近零阈值为 1 mm/rad 的数值诊断，不是实体奇异报警。采样可达空间仅做几何统计，不能判断自碰撞或地面、障碍的可行性。
- 以当前底盘位姿及小时间步的机体系平面速度估计底盘位姿，再逆解同一世界 TCP 目标。可选保持工具朝向，不保证同时可达。研究脚本以 33 ms 步进应用求解结果，真实运行全向轮与关节伺服；对照臂保持原姿态。默认原生与网页操作不打开该控制。

## 复现

从仓库根目录按[环境](ENVIRONMENT.md)设置 WSL 中的项目 Python 与上游 LeKiwi 包。使用独立输出：

~~~bash
set -eu
repo="$(printenv LEKIWI_ROOT || printf '%s/projects/lekiwi' "$HOME")"
py="$repo/.venv/bin/python"
export PYTHONPATH="$PWD/extension:$repo/packages/lekiwi_sim:$repo/packages/lekiwi_teleoperate"
out=$(mktemp -d)
"$py" -B -m unittest discover -s extension/tests -p test_kinematics.py -v
"$py" -B scripts/check-lekiwi-kinematics.py --output "$out/kinematics" --samples 768
~~~

对每种末端输出3个已知真目标的 FK→IK、差分 Jacobian 对照、不可达目标、固定种子可达点 CSV，以及慢/中/快三组真实底盘运动下的补偿/不补偿配对。对照没有故意接触方块，不把 TCP 稳定位姿当作接触任务达标；更不替代实物标定或实际控制频率测试。
