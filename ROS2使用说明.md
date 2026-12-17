# ROS 2 兼容说明（可选）

SRTP 物理仿真与桌面部署**不依赖 ROS 2**。先用 [公开部署说明](docs/INSTALL.md)跑通 MuJoCo。项目保留一个独立的进程间通信检查，不代表 LeKiwi 实体硬件或 ROS 2 仿真桥已经接入。

若研究本身需要 ROS 2，请按 [官方 Jazzy Ubuntu 安装说明](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html)在 Ubuntu 24.04 配置官方软件源，再安装 ROS 2 和示例包。仓库不更改你的 apt 源、WSL 配置或 shell 启动文件。

```bash
sudo bash scripts/install-ros2.sh
bash scripts/verify-ros2.sh
bash scripts/check-ros2-communication.sh
```

探针限定同一机器的临时 ROS 域，仅运行示例发布者和订阅者，测试日志保存到新的临时目录。若只需要 SRTP 实验台，跳过本页。
