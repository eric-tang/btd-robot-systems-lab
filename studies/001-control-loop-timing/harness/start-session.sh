#!/usr/bin/env bash
# Start a Study 001 measurement session on the test machine, detached in tmux (session "s001").
# Run from the control station after harness/sync.sh; then disconnect until it ends.
#   studies/001-control-loop-timing/harness/start-session.sh                 # formal session
#   studies/001-control-loop-timing/harness/start-session.sh --dev --configs e01,o1 --repeats 1 \
#       --warmup-s 5 --duration-s 20 --gap-s 5
#   studies/001-control-loop-timing/harness/start-session.sh --resume <session id>
# Progress, from the control station, without staying connected:
#   harness/remote.sh 'tail -3 $LAB_DATA_DIR/session.out'
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/../../../harness/lab-common.sh"

args=""
(( $# )) && args="$(printf '%q ' "$@")"  # with no arguments printf would still emit ''
data="$(remote_abs "$LAB_DATA_DIR")"
dir="$(remote_abs "$LAB_REMOTE_DIR")"
ssh "${SSH_OPTS[@]}" "$LAB_HOST" bash -s <<REMOTE
set -euo pipefail
if tmux has-session -t s001 2>/dev/null; then
  echo "error: a session (tmux s001) is already running" >&2; exit 1
fi
cat > "$data/session-launch.sh" <<'INNER'
cd "$dir"
source /opt/ros/jazzy/setup.bash
source install/setup.bash
export LAB_DATA_DIR="$data"
python3 studies/001-control-loop-timing/harness/session.py $args >> "\$LAB_DATA_DIR/session.out" 2>&1
INNER
tmux new-session -d -s s001 "bash $data/session-launch.sh"
echo "started tmux session s001 on the test machine"
REMOTE
