# LeKiwi 通用坐标、运动学与移动底盘补偿

这是 MuJoCo 研究入口，不替换现有采集、遥控、直推或模型训练默认行为。末端由当前仿真加载，原装夹爪、旧刚性板和带被动滑块的柔顺板使用同一套坐标和解算；不会把夹爪开合或柔顺滑移算进五个可控几何自由度。

## 坐标口径

齐次矩阵 T_A_B 把 B 系坐标变换到 A 系。距离为 m，几何关节角和角误差为 rad；项目原九维动作中的关节目标和底盘偏航速率仍为度和度/秒，不能直接传入弧度。矩阵工具位于 [kinematics.py](../extension/srtp_lekiwi/kinematics.py)。

~~~text
world
├─ base → arm → wrist → mount → tcp
├─ object    （独立自由体，通过接触与工具和地面相互作用）
└─ target    （调用方明确给定 T_world_target）

相机挂载体 → camera    （根据实际挂载体位姿换算到 world）
~~~

- arm 是机械臂座，不是底盘中心；mount 由真实腕部位姿和工具配置的安装偏移、转角建立。TCP 仍锚定旧几何或新 MJCF site，柔顺板 TCP 随实际被动压缩移动，不用标称 320/340 mm 代替。
- Kinematics.frames() 返回同一姿态的 T_world_frame；transform(source,destination) 返回 T_destination_source。世界平面偏航从 +X 朝 +Y 为正。不存在的目标或相机不补造。
- MuJoCo 原生相机轴为右、上、后；默认输出的 OpenCV 轴为右、下、前，把相机右乘 diag(1,−1,−1,1)。两者是同一个相机，不是重新标定。front 三种末端都有；拆除夹爪后，原腕部相机不在两个推板模型里，不补造。[MuJoCo 3.3.6 相机说明](https://mujoco.readthedocs.io/en/3.3.6/XMLreference.html#body-camera)

## 求解和底盘补偿

- 正运动学复制当前全状态的广义位置，在独立 MjData 内计算所需姿态；只覆盖明确提供的几何关节和底盘假设，不动仿真、不步进。FK/Jacobian/IK 参考系支持 world、base、arm；姿态图也可转换 TCP、物体、目标和相机。
- 逆运动学在五个关节与对应执行器允许区间的交集中寻优。默认只解三维位置；提供 3×3 旋转时会一起对姿态求解。五自由度通常不能任意满足六维目标，读取 converged、位置和朝向残差，不拿最后一次迭代当成功。[MuJoCo 3.3.6 Jacobian](https://mujoco.readthedocs.io/en/3.3.6/APIreference/APIfunctions.html#mj-jac)作用在实际 TCP 世界位置上，而非只在腕关节原点。
- 奇异检查报告当前任务 Jacobian 的秩、最小奇异值和距离限位不足 0.5° 的关节。朝向行用 0.10 m/rad 量纲缩放，近零阈值为 1 mm/rad 的数值诊断，不是实体奇异报警。采样可达空间仅做几何统计，不能判断自碰撞或地面、障碍的可行性。
- 以当前底盘位姿及小时间步的机体系平面速度估计底盘位姿，再逆解同一世界 TCP 目标。可选保持工具朝向，不保证同时可达。研究脚本以 33 ms 步进应用求解结果，真实运行全向轮与关节伺服；对照臂保持原姿态。默认原生与网页操作不打开该控制。

## 刚板转向的空间关系

在默认推姿下，底盘系 +X 向前、+Y 向左，刚板工作面中心在碰撞盒中心沿自身 +X 前移 4 mm 处。以下是固定其他轴、单轴正向扰动 1° 的几何复算。数值仅适用于该姿态，不作为转弯控制增益。

| 扰动 | 面心横移 | 工作面法线水平角变化 |
|---|---:|---:|
| 底盘原地偏航 | +5.931 mm | +1.000° |
| 肩旋 | −4.759 mm | −1.000° |
| 腕滚 | +0.148 mm | +0.962° |

肩旋轴和底盘偏航轴不共点。两轴的朝向变化抵消时，面心仍可平移。腕滚轴在板面系约为 (−0.272, 0, 0.962)，腕滚 1° 时板面宽度方向 ±40 mm 两点的前后位移相差约 1.344 mm。即使面心偏差很小，也可能只剩单侧接触。三俯仰轴锁定的是目标值，重建姿态应使用实测关节位置。雅可比角速度行不能直接当作一般姿态下的欧拉角变化率。

令 P 为板面中心，B 为底盘中心，C 为方块质心，n 为从方块后面指向箱内的单位法向，t 为 n 在水平面内逆时针转 90° 的单位切向。平面运动时后材料面中心 M = C − 0.04 n。速度均用同一坐标系，角速度用 rad/s。

- 机器人一侧，vP = vB + ωB × (P−B) + Σ[ai × (P−Oi)] q̇i。ai 和 Oi 是当前各关节的单位轴与轴上点。仅用底盘杠杆项适用于相对底盘固定的手臂。
- 方块一侧，vM = vC − 0.04 ω箱 t。几何横差 e = t·(P−M)，其变化率为 t·(vP−vC) − ω箱 n·(P−C)。跟随箱心速度会漏掉后面中心随箱转动的速度。
- 在箱体系中，接触点 (−0.04, y) 处的平面力贡献偏航力矩 −0.04 Fy − y Fx。还需计入各点自身力矩和地面等其他作用。接触点的等权平均、法向载荷中心与几何面心分别记录。腕滚能改变力矩的条件需实测，不能由正运动学推断箱心偏转方向。

`compensate(target_world, ...)` 只接受世界系目标。默认及显式 `reference='world'` 等价。传入 `base` 或 `arm` 会报错。需要局部系逆解时调用 `solve` 并提供该坐标系内的目标。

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
