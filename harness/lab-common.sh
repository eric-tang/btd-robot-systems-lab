# Shared settings for harness scripts. Sourced, not executed.
HARNESS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HARNESS_DIR/.." && pwd)"

if [[ ! -f "$HARNESS_DIR/lab.env" ]]; then
  echo "error: $HARNESS_DIR/lab.env not found; copy lab.env.example and fill it in" >&2
  exit 1
fi
# shellcheck source=/dev/null
source "$HARNESS_DIR/lab.env"
: "${LAB_HOST:?LAB_HOST not set in lab.env}"
: "${LAB_REMOTE_DIR:?LAB_REMOTE_DIR not set in lab.env}"
: "${LAB_DATA_DIR:?LAB_DATA_DIR not set in lab.env}"

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=10)

# Remote paths may be relative to the remote home. For use inside remote shell
# snippets, turn a relative path into one that the remote shell expands from $HOME.
remote_abs() { if [[ "$1" == /* ]]; then printf '%s' "$1"; else printf '$HOME/%s' "$1"; fi; }
