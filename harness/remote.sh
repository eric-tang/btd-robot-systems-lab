#!/usr/bin/env bash
# Run a command on the test machine, in the synced tree, with ROS 2 sourced when present.
#   harness/remote.sh 'colcon build --symlink-install'
#   harness/remote.sh ros2 control list_hardware_interfaces
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lab-common.sh"

if [[ $# -eq 0 ]]; then
  echo "usage: $0 <command...>" >&2
  exit 2
fi

# A single argument is passed through as a shell snippet; several are quoted individually.
if [[ $# -eq 1 ]]; then
  cmd="$1"
else
  cmd="$(printf '%q ' "$@")"
fi

# The remote script avoids set -u: ROS setup scripts reference unset variables.
ssh "${SSH_OPTS[@]}" "$LAB_HOST" bash -s <<EOF
set -eo pipefail
mkdir -p "$(remote_abs "$LAB_REMOTE_DIR")"
cd "$(remote_abs "$LAB_REMOTE_DIR")"
[[ -f /opt/ros/jazzy/setup.bash ]] && source /opt/ros/jazzy/setup.bash
[[ -f install/setup.bash ]] && source install/setup.bash
export LAB_DATA_DIR="$(remote_abs "$LAB_DATA_DIR")"
$cmd
EOF
