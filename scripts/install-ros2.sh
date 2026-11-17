#!/usr/bin/env bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
export LC_ALL=C.UTF-8
cd /mnt/d/Agent/Chatgpt/SRTP
exec > >(tee -a evidence/ros2-install/install.log) 2>&1
date -Is
. /etc/os-release
test "$VERSION_ID" = 24.04
curl -fsSL --connect-timeout 15 --max-time 60 https://mirrors.ustc.edu.cn/rosdistro/ros.key -o evidence/ros2-install/ros.key
gpg --show-keys --with-fingerprint evidence/ros2-install/ros.key
install -m 644 evidence/ros2-install/ros.key /usr/share/keyrings/ros-archive-keyring.gpg
printf '%s\n' 'deb [arch=amd64 signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] https://mirrors.tuna.tsinghua.edu.cn/ros2/ubuntu/ noble main' > /etc/apt/sources.list.d/ros2.list
apt-get -o Acquire::Retries=1 -o Acquire::http::Timeout=30 update
apt-get -s install ros-jazzy-desktop ros-dev-tools language-pack-zh-hans fonts-noto-cjk > evidence/ros2-install/apt-plan.txt
if grep -q '^Remv ' evidence/ros2-install/apt-plan.txt; then
  echo 'STOP: dependency plan removes existing packages; review apt-plan.txt'
  exit 1
fi
apt-get -y -o Acquire::Retries=1 -o Acquire::http::Timeout=30 install ros-jazzy-desktop ros-dev-tools language-pack-zh-hans fonts-noto-cjk
locale-gen zh_CN.UTF-8 en_US.UTF-8
update-locale LANG=zh_CN.UTF-8
if ! grep -qF 'source /opt/ros/jazzy/setup.bash' /home/kotofa/.bashrc; then
  printf '\n# ROS 2 Jazzy\nsource /opt/ros/jazzy/setup.bash\n' >> /home/kotofa/.bashrc
fi
date -Is
echo INSTALL_COMPLETE
