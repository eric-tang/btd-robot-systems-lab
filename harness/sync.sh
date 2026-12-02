#!/usr/bin/env bash
# Copy the working tree (including uncommitted changes) to the test machine and
# record the source revision in REVISION there.
#   harness/sync.sh            sync
#   harness/sync.sh --dry-run  show what would change
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lab-common.sh"

rsync_extra=()
if [[ "${1:-}" == "--dry-run" ]]; then
  rsync_extra+=(--dry-run --itemize-changes)
fi

rev="$(git -C "$REPO_ROOT" rev-parse HEAD)"
if [[ -n "$(git -C "$REPO_ROOT" status --porcelain)" ]]; then
  rev="${rev}-dirty"
fi

# Never change the tree under a running measurement session (studies/*/harness/start-session.sh).
if ssh "${SSH_OPTS[@]}" "$LAB_HOST" "tmux has-session -t s001 2>/dev/null"; then
  echo "error: a measurement session (tmux s001) is running on the test machine; not syncing" >&2
  exit 1
fi

ssh "${SSH_OPTS[@]}" "$LAB_HOST" "mkdir -p $LAB_REMOTE_DIR $LAB_DATA_DIR"

# --delete removes files deleted locally; excluded paths (build outputs, local
# config) are neither copied nor deleted on the remote side.
rsync -az --delete "${rsync_extra[@]}" \
  -e "ssh ${SSH_OPTS[*]}" \
  --exclude '.git/' \
  --exclude 'build/' --exclude 'install/' --exclude 'log/' \
  --exclude '__pycache__/' --exclude '.pytest_cache/' --exclude '.venv/' \
  --exclude 'harness/lab.env' \
  --exclude 'REVISION' \
  "$REPO_ROOT/" "$LAB_HOST:$LAB_REMOTE_DIR/"

if [[ "${1:-}" != "--dry-run" ]]; then
  ssh "${SSH_OPTS[@]}" "$LAB_HOST" "echo $rev > $LAB_REMOTE_DIR/REVISION"
  echo "synced $rev -> $LAB_HOST:$LAB_REMOTE_DIR"
fi
