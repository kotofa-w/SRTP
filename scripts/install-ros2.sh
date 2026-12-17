#!/usr/bin/env bash
# Optional: run after configuring the official ROS 2 Jazzy apt source.
set -euo pipefail
if [ "$(id -u)" -ne 0 ]; then
  echo 'Run as root after following the Jazzy Ubuntu instructions in ROS2使用说明.md.' >&2
  exit 1
fi
if ! apt-cache show ros-jazzy-ros-base >/dev/null 2>&1; then
  echo 'ROS 2 Jazzy packages are not visible. Configure the official apt source and run apt update first.' >&2
  exit 1
fi
apt-get install --no-install-recommends ros-jazzy-ros-base ros-jazzy-demo-nodes-cpp ros-jazzy-demo-nodes-py
