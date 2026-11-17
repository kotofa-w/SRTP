#!/usr/bin/env bash
set -eo pipefail
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
source /opt/ros/jazzy/setup.bash
export ROS_DOMAIN_ID=89 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
timeout 15s ros2 run demo_nodes_cpp talker > "$project/evidence/lekiwi/ros-talker.log" 2>&1 &
talker=$!
trap 'kill "$talker" 2>/dev/null || true; wait "$talker" 2>/dev/null || true' EXIT
sleep 2
set +e
timeout 8s ros2 run demo_nodes_py listener > "$project/evidence/lekiwi/ros-listener.log" 2>&1
result=$?
set -e
test "$result" = 124
grep -q 'I heard:' "$project/evidence/lekiwi/ros-listener.log"
echo ROS2_JAZZY_COMMUNICATION_PASS
