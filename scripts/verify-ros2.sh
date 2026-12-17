#!/usr/bin/env bash
# Optional: check the installed nodes without changing shell or WSL settings.
set -eo pipefail
if [ ! -r /opt/ros/jazzy/setup.bash ]; then
  echo 'ROS 2 Jazzy not found. See ROS2使用说明.md.' >&2
  exit 1
fi
source /opt/ros/jazzy/setup.bash
ros2 pkg prefix demo_nodes_cpp
ros2 pkg prefix demo_nodes_py
