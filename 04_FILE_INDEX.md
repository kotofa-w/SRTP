# 文件索引

扫描日期：2026-11-17（Asia/Hong_Kong）
根目录：D:/Agent/Chatgpt/SRTP；Git 分支 `main`；版本以 `git rev-parse HEAD` 为准。

使用 rg --files --hidden 枚举，遵守 .gitignore，不跟随符号链接；排除可再生的 __pycache__、pyc、egg-info 和 .venv，不扫描 WSL 外部源码、运行数据和模型目录。
本项目范围共 93 个文件，以下为完整路径清单。

入口：01_PROJECT.md 管目标；02_STATUS.md 为唯一当前状态；03_HISTORY.md 管历史；docs/ 管环境、开发与程序接口说明；scripts/ 为运行入口；extension/ 为扩展维护源；evidence/ 为验收与必要失败证据；work/ 为已保留探针及小型过程产物。

| 相对路径 | 类型 |
| --- | --- |
| .gitattributes | .gitattributes |
| .gitignore | .gitignore |
| 01_PROJECT.md | .md |
| 02_STATUS.md | .md |
| 03_HISTORY.md | .md |
| 04_FILE_INDEX.md | .md |
| AGENTS.md | .md |
| MUJOCO_LOG.TXT | .TXT |
| ROS2使用说明.md | .md |
| docs/AUTOMATION_INTERFACES.md | .md |
| docs/DEVELOPMENT.md | .md |
| docs/ENVIRONMENT.md | .md |
| docs/EVALUATION.md | .md |
| evidence/lekiwi/bridge-host.log | .log |
| evidence/lekiwi/bridge-run/bridge-host.json | .json |
| evidence/lekiwi/bridge-run/scene.xml | .xml |
| evidence/lekiwi/bridge-smoke.json | .json |
| evidence/lekiwi/collection.json | .json |
| evidence/lekiwi/collection.log | .log |
| evidence/lekiwi/control-check.json | .json |
| evidence/lekiwi/control-check.log | .log |
| evidence/lekiwi/dataset.json | .json |
| evidence/lekiwi/dataset.log | .log |
| evidence/lekiwi/environment-check.log | .log |
| evidence/lekiwi/environment.json | .json |
| evidence/lekiwi/evaluation-20261117/evaluation.json | .json |
| evidence/lekiwi/ffmpeg-install.log | .log |
| evidence/lekiwi/keyboard-ui.log | .log |
| evidence/lekiwi/keyboard.json | .json |
| evidence/lekiwi/learning-install.log | .log |
| evidence/lekiwi/physics-install-proxy.log | .log |
| evidence/lekiwi/physics-install.log | .log |
| evidence/lekiwi/push-visual.log | .log |
| evidence/lekiwi/pushing.json | .json |
| evidence/lekiwi/requirements-native.txt | .txt |
| evidence/lekiwi/ros-communication.log | .log |
| evidence/lekiwi/ros-listener.log | .log |
| evidence/lekiwi/ros-talker.log | .log |
| evidence/lekiwi/setup.log | .log |
| evidence/lekiwi/training.log | .log |
| evidence/lekiwi/training_metrics.json | .json |
| evidence/lekiwi/trial-entry-20261117/cli-smoke.log | .log |
| evidence/lekiwi/trial-entry-20261117/final-check.json | .json |
| evidence/lekiwi/trial-entry-20261117/terminal-check.json | .json |
| evidence/lekiwi/trial-entry-20261117/terminal-interrupt.log | .log |
| evidence/lekiwi/trial-entry-20261117/terminal-q.log | .log |
| evidence/lekiwi/upstream-client-host-02.log | .log |
| evidence/lekiwi/upstream-client-host-03.log | .log |
| evidence/lekiwi/upstream-client-host.log | .log |
| evidence/lekiwi/upstream-client-smoke-02.json | .json |
| evidence/lekiwi/upstream-client-smoke-03.json | .json |
| evidence/lekiwi/upstream-client-smoke.json | .json |
| evidence/lekiwi/viewer-running.log | .log |
| evidence/lekiwi/viewer.log | .log |
| evidence/ros2-install/apt-plan.txt | .txt |
| evidence/ros2-install/configure.log | .log |
| evidence/ros2-install/install.log | .log |
| evidence/ros2-install/listener.log | .log |
| evidence/ros2-install/repair.log | .log |
| evidence/ros2-install/ros.key | .key |
| evidence/ros2-install/talker.log | .log |
| evidence/ros2-install/verify.log | .log |
| extension/pyproject.toml | .toml |
| extension/srtp_lekiwi/__init__.py | .py |
| extension/srtp_lekiwi/bridge.py | .py |
| extension/srtp_lekiwi/cli.py | .py |
| extension/srtp_lekiwi/data.py | .py |
| extension/srtp_lekiwi/evaluation.py | .py |
| extension/srtp_lekiwi/learning.py | .py |
| extension/srtp_lekiwi/pushing.py | .py |
| extension/srtp_lekiwi/simulation.py | .py |
| extension/srtp_lekiwi/teleoperation.py | .py |
| scripts/check-lekiwi-evaluation.py | .py |
| scripts/check-lekiwi-trial.py | .py |
| scripts/check-ros2-communication.sh | .sh |
| scripts/collect-lekiwi-evidence.py | .py |
| scripts/install-lekiwi-learning.sh | .sh |
| scripts/install-lekiwi-system.sh | .sh |
| scripts/install-ros2.sh | .sh |
| scripts/repair-wsl1.sh | .sh |
| scripts/run-lekiwi.sh | .sh |
| scripts/setup-lekiwi.sh | .sh |
| scripts/start-lekiwi-trial.ps1 | .ps1 |
| scripts/verify-ros2.sh | .sh |
| scripts/wsl1-lock.c | .c |
| work/bridge-smoke.py | .py |
| work/push_probe/scene.xml | .xml |
| work/push_search.py | .py |
| work/push_search/scene.xml | .xml |
| work/push_verified_01/pushing_metrics.json | .json |
| work/push_verified_01/scene.xml | .xml |
| work/push_verified_01/trajectory.npz | .npz |
| work/upstream-client-smoke.py | .py |
