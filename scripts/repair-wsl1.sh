#!/usr/bin/env bash
set -euo pipefail
cd /mnt/d/Agent/Chatgpt/SRTP
exec > >(tee evidence/ros2-install/repair.log) 2>&1
gcc -Wall -Wextra -shared -fPIC scripts/wsl1-lock.c -ldl -o /tmp/srtp-wsl1-lock.so
trap 'rm -f /tmp/srtp-wsl1-lock.so' EXIT
LD_PRELOAD=/tmp/srtp-wsl1-lock.so systemd-sysusers basic.conf systemd-journal.conf systemd-network.conf
LD_PRELOAD=/tmp/srtp-wsl1-lock.so dpkg --configure -a
dpkg --audit
locale-gen zh_CN.UTF-8 en_US.UTF-8
update-locale LANG=zh_CN.UTF-8
if ! grep -qF 'source /opt/ros/jazzy/setup.bash' /home/kotofa/.bashrc; then
  printf '\n# ROS 2 Jazzy\nsource /opt/ros/jazzy/setup.bash\n' >> /home/kotofa/.bashrc
fi
echo REPAIR_COMPLETE
