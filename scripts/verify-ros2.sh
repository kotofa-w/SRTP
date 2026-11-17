#!/usr/bin/env bash
set -eo pipefail
cd /mnt/d/Agent/Chatgpt/SRTP
exec > >(tee evidence/ros2-install/verify.log) 2>&1
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=87
export ROS_LOCALHOST_ONLY=1
export PYTHONUNBUFFERED=1
echo "ROS_DISTRO=$ROS_DISTRO"
ros2 --help >/dev/null
dpkg-query -W ros-jazzy-desktop ros-dev-tools language-pack-zh-hans fonts-noto-cjk
locale
fc-match ':lang=zh-cn'
dpkg --audit
timeout 18s ros2 run demo_nodes_cpp talker > evidence/ros2-install/talker.log 2>&1 &
talker=$!
trap 'kill "$talker" 2>/dev/null || true; wait "$talker" 2>/dev/null || true' EXIT
sleep 3
set +e
timeout 10s ros2 run demo_nodes_py listener > evidence/ros2-install/listener.log 2>&1
result=$?
set -e
test "$result" = 124
grep -q 'I heard:' evidence/ros2-install/listener.log
echo TALKER_LISTENER_PASS
