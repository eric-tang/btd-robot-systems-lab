#!/usr/bin/env bash
# One-time setup of the test machine: ROS 2 Jazzy (Debian packages) plus the
# tools the studies need. Run ON the test machine as the normal user; it asks
# for sudo. Safe to re-run.
#
# Steps follow the official guide (read 2026-11-27):
# https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html
#
# It changes no kernel, scheduler, power or rtprio settings.
set -euo pipefail

. /etc/os-release
if [[ "${UBUNTU_CODENAME:-$VERSION_CODENAME}" != "noble" ]]; then
  echo "error: expected Ubuntu 24.04 (noble), found $PRETTY_NAME" >&2
  exit 1
fi
locale | grep -q 'UTF-8' || { echo "error: locale is not UTF-8; see the guide's locale step" >&2; exit 1; }

echo "== ROS 2 apt source"
sudo apt-get install -y software-properties-common curl
sudo add-apt-repository -y universe
if ! dpkg -s ros2-apt-source >/dev/null 2>&1; then
  ROS_APT_SOURCE_VERSION=$(curl -fsSL -o /dev/null -w '%{url_effective}' \
    https://github.com/ros-infrastructure/ros-apt-source/releases/latest | awk -F/ '{print $NF}')
  curl -fL -o /tmp/ros2-apt-source.deb \
    "https://github.com/ros-infrastructure/ros-apt-source/releases/download/${ROS_APT_SOURCE_VERSION}/ros2-apt-source_${ROS_APT_SOURCE_VERSION}.noble_all.deb"
  sudo dpkg -i /tmp/ros2-apt-source.deb
fi
sudo apt-get update

echo "== ROS 2 Jazzy and ros2_control"
sudo apt-get install -y \
  ros-dev-tools \
  ros-jazzy-ros-base \
  ros-jazzy-ros2-control \
  ros-jazzy-ros2-controllers

echo "== Study tools"
# build-essential/cmake: build the probe plugin; trace-cmd: kernel trace (V2);
# stress-ng: controlled CPU load; tmux: detached runs.
sudo apt-get install -y build-essential cmake trace-cmd stress-ng tmux

echo "== Record what was installed"
log_dir="${LAB_DATA_DIR:-$HOME/lab-data}/setup"
mkdir -p "$log_dir"
log="$log_dir/install-$(date +%Y%m%d-%H%M%S).txt"
{
  echo "date: $(date -Is)"
  echo "os: $PRETTY_NAME"
  echo "kernel: $(uname -r)"
  echo "ros2-apt-source: $(dpkg-query -W -f='${Version}' ros2-apt-source)"
  echo "--- packages"
  dpkg-query -W -f='${Package} ${Version}\n' 'ros-jazzy-*' build-essential cmake trace-cmd stress-ng tmux g++ | sort
} > "$log"
echo "wrote $log ($(grep -c '^ros-jazzy-' "$log") ros-jazzy packages)"
