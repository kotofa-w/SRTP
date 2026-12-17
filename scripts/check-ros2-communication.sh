#!/usr/bin/env bash
set -eo pipefail
out=$(mktemp -d)
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=89 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
timeout 15s ros2 run demo_nodes_cpp talker > "$out/ros-talker.log" 2>&1 &
talker=$!
trap 'kill "$talker" 2>/dev/null || true; wait "$talker" 2>/dev/null || true' EXIT
sleep 2
set +e
timeout 8s ros2 run demo_nodes_py listener > "$out/ros-listener.log" 2>&1
result=$?
set -e
test "$result" = 124
grep -q 'I heard:' "$out/ros-listener.log"
printf 'ROS2_JAZZY_COMMUNICATION_PASS logs=%s\n' "$out"
